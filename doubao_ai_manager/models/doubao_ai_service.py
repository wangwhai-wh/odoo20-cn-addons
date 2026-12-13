# -*- coding: utf-8 -*-
import json
import logging
import re
import time
from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import html2plaintext

_logger = logging.getLogger(__name__)

CFG_KEYS = {
    'enabled': 'doubao_ai.enabled',
    'base_url': 'doubao_ai.base_url',
    'api_key': 'doubao_ai.api_key',
    'model': 'doubao_ai.model',
    'temperature': 'doubao_ai.temperature',
    'timeout': 'doubao_ai.timeout',
    'retries': 'doubao_ai.retries',
    'fail_streak_limit': 'doubao_ai.fail_streak_limit',
    'circuit_minutes': 'doubao_ai.circuit_minutes',
    'auto_reply_mode': 'doubao_ai.auto_reply_mode',
    'auto_reply_threshold': 'doubao_ai.auto_reply_threshold',
    'sla_hours': 'doubao_ai.sla_hours',
    'cs_models': 'doubao_ai.cs_models',
    'default_tolerance': 'doubao_ai.default_tolerance',
    'default_days_window': 'doubao_ai.default_days_window',
}

DEFAULT_BASE_URL = 'https://ark.cn-beijing.volces.com/api/v3'
DEFAULT_MODEL = 'doubao-seed-1-6-250615'
RETRYABLE_STATUS = (408, 409, 425, 429, 500, 502, 503, 504)

SYSTEM_PROMPT = """你是一家企业的中文客服助手，负责根据知识库回答客户来信。
要求：
1. 只用中文，语气礼貌、简洁，控制在 200 字以内；
2. 只依据给出的知识库与单据信息作答，不要编造价格、库存、承诺赔付；
3. 知识库没有覆盖、或涉及退款/投诉/纠纷/法律问题时，need_human=true；
4. 只输出一个 JSON 对象，不要输出多余文字，格式：
{"reply": "给客户的答复正文", "confidence": 0.0-1.0, "need_human": false, "matched_faq": "命中的知识库问题或空字符串"}
"""

SUMMARY_PROMPT = """你是财务对账分析助手。根据给定的对账结果，用中文写一段不超过 300 字的对账结论：
先一句话总结差异规模，再按业务线指出最需要关注的问题，最后给 2-3 条可执行的处理建议。
不要编造没有出现的数据。"""


class DoubaoAiService(models.AbstractModel):
    _name = 'doubao.ai.service'
    _description = '豆包 AI 服务（火山方舟 / OpenAI 兼容）'

    # ------------------------------------------------------------------
    # 配置
    # ------------------------------------------------------------------
    @api.model
    def _get_config(self):
        ICP = self.env['ir.config_parameter'].sudo()
        cfg = {}
        for key, param in CFG_KEYS.items():
            cfg[key] = ICP.get_str(param)
        cfg['enabled'] = cfg['enabled'] in ('1', 'True', 'true')
        cfg['base_url'] = (cfg['base_url'] or DEFAULT_BASE_URL).strip()
        cfg['model'] = (cfg['model'] or DEFAULT_MODEL).strip()
        for key, default in (('temperature', 0.3), ('auto_reply_threshold', 0.7)):
            try:
                cfg[key] = float(cfg[key] or default)
            except ValueError:
                cfg[key] = default
        for key, default in (('timeout', 30), ('retries', 2), ('fail_streak_limit', 5),
                             ('circuit_minutes', 10), ('sla_hours', 24),
                             ('default_days_window', 7)):
            try:
                cfg[key] = int(float(cfg[key] or default))
            except ValueError:
                cfg[key] = default
        cfg['auto_reply_mode'] = cfg['auto_reply_mode'] or 'draft'
        cfg['cs_models'] = cfg['cs_models'] or 'sale.order,account.move,purchase.order,project.task'
        return cfg

    @api.model
    def is_enabled(self):
        cfg = self._get_config()
        return bool(cfg['enabled'] and cfg['api_key'] and cfg['base_url'])

    @api.model
    def _system_prompt(self, code, default):
        """取可维护的提示词模板；模板缺失或被停用时回落到代码内置默认值。"""
        if 'doubao.prompt.template' not in self.env:
            return default
        tpl = self.env['doubao.prompt.template'].sudo().search(
            [('code', '=', code), ('active', '=', True)], limit=1)
        return (tpl.system_prompt or '').strip() or default

    # ------------------------------------------------------------------
    # 调用日志与熔断
    # ------------------------------------------------------------------
    @api.model
    def _log_call(self, purpose, cfg=None, success=False, duration_ms=0, http_status=0, attempt=1,
                  request_excerpt='', response_excerpt='', error='', usage=None):
        usage = usage or {}
        vals = {
            'purpose': purpose,
            'model': (cfg or {}).get('model'),
            'user_id': self.env.user.id,
            'duration_ms': duration_ms,
            'success': success,
            'http_status': http_status,
            'attempt': attempt,
            'prompt_tokens': int(usage.get('prompt_tokens') or 0),
            'completion_tokens': int(usage.get('completion_tokens') or 0),
            'total_tokens': int(usage.get('total_tokens') or 0),
            'error': (error or '')[:2000],
            'request_excerpt': (request_excerpt or '')[:1000],
            'response_excerpt': (response_excerpt or '')[:1000],
            'company_id': self.env.company.id,
        }
        try:
            return self.env['doubao.ai.log'].sudo().create(vals)
        except Exception:  # noqa: BLE001  日志失败不能影响业务
            _logger.exception('豆包AI：写入调用日志失败')
            return self.env['doubao.ai.log']

    @api.model
    def _circuit_open(self, cfg):
        """近 N 分钟内真实失败次数达到阈值时短路，避免每张工单都干等超时。"""
        limit = cfg.get('fail_streak_limit') or 0
        if limit <= 0:
            return False, 0
        since = fields.Datetime.now() - timedelta(minutes=max(cfg.get('circuit_minutes') or 10, 1))
        fails = self.env['doubao.ai.log'].sudo().search_count([
            ('success', '=', False),
            ('http_status', '>', 0),
            ('create_date', '>=', since),
        ])
        return fails >= limit, fails

    # ------------------------------------------------------------------
    # 底层调用
    # ------------------------------------------------------------------
    @api.model
    def _chat(self, messages, max_tokens=800, purpose='other'):
        """调用 OpenAI 兼容的 /chat/completions，失败返回 None（调用方走降级分支）。"""
        content, _log = self._chat_ex(messages, max_tokens=max_tokens, purpose=purpose)
        return content

    @api.model
    def _chat_ex(self, messages, max_tokens=800, purpose='other'):
        """带日志、重试与熔断的调用，返回 (content_or_None, log_record)。"""
        cfg = self._get_config()
        excerpt = ''
        for msg in reversed(messages):
            if msg.get('role') == 'user':
                excerpt = (msg.get('content') or '')[:600]
                break
        if not (cfg['enabled'] and cfg['api_key'] and cfg['base_url']):
            log = self._log_call(purpose, cfg, error='未启用大模型，或未填写 API Key / 接口地址',
                                 request_excerpt=excerpt)
            return None, log
        try:
            import requests
        except ImportError:  # pragma: no cover
            _logger.warning('豆包AI：缺少 requests 依赖，无法调用大模型')
            log = self._log_call(purpose, cfg, error='服务器缺少 requests 依赖', request_excerpt=excerpt)
            return None, log

        opened, fails = self._circuit_open(cfg)
        if opened:
            log = self._log_call(
                purpose, cfg, request_excerpt=excerpt,
                error='熔断中：近 %s 分钟已失败 %s 次，暂停外呼（可在设置中调整阈值）' % (
                    cfg['circuit_minutes'], fails))
            return None, log

        url = cfg['base_url'].rstrip('/') + '/chat/completions'
        payload = {
            'model': cfg['model'],
            'messages': messages,
            'temperature': cfg['temperature'],
            'max_tokens': max_tokens,
        }
        headers = {
            'Authorization': 'Bearer %s' % cfg['api_key'],
            'Content-Type': 'application/json',
        }
        attempts = max(cfg['retries'], 0) + 1
        log = self.env['doubao.ai.log']
        for attempt in range(1, attempts + 1):
            started = time.monotonic()
            try:
                resp = requests.post(url, json=payload, headers=headers, timeout=cfg['timeout'])
                duration = int((time.monotonic() - started) * 1000)
                if resp.status_code >= 400:
                    _logger.warning('豆包AI 调用失败 HTTP %s: %s', resp.status_code, resp.text[:300])
                    log = self._log_call(
                        purpose, cfg, duration_ms=duration, http_status=resp.status_code,
                        attempt=attempt, request_excerpt=excerpt,
                        response_excerpt=resp.text[:600],
                        error='HTTP %s：%s' % (resp.status_code, resp.text[:600]))
                    if resp.status_code in RETRYABLE_STATUS and attempt < attempts:
                        time.sleep(min(attempt, 3))
                        continue
                    return None, log
                data = resp.json()
                content = (data.get('choices') or [{}])[0].get('message', {}).get('content') or None
                log = self._log_call(
                    purpose, cfg, success=bool(content), duration_ms=duration,
                    http_status=resp.status_code, attempt=attempt, request_excerpt=excerpt,
                    response_excerpt=content or '', usage=data.get('usage') or {},
                    error='' if content else '模型返回内容为空')
                return content, log
            except Exception as exc:  # noqa: BLE001
                duration = int((time.monotonic() - started) * 1000)
                _logger.warning('豆包AI 调用异常（第 %s 次）: %s', attempt, exc)
                log = self._log_call(
                    purpose, cfg, duration_ms=duration, attempt=attempt,
                    request_excerpt=excerpt, error='%s: %s' % (type(exc).__name__, exc))
                if attempt < attempts:
                    time.sleep(min(attempt, 3))
                    continue
                return None, log
        return None, log

    @api.model
    def probe(self):
        """连接测试：返回结构化结果，供设置页展示。"""
        _content, log = self._chat_ex(
            [{'role': 'user', 'content': '只回复两个字：你好'}], max_tokens=20, purpose='test')
        result = {
            'ok': bool(log and log.success),
            'reply': (log.response_excerpt or '').strip() if log else '',
            'model': log.model if log else '',
            'duration_ms': log.duration_ms if log else 0,
            'http_status': log.http_status if log else 0,
            'attempt': log.attempt if log else 0,
            'error': (log.error or '').strip() if log else '',
        }
        return result

    @api.model
    def _parse_json(self, text):
        if not text:
            return None
        text = text.strip()
        text = re.sub(r'^```(?:json)?', '', text)
        text = re.sub(r'```$', '', text).strip()
        try:
            return json.loads(text)
        except ValueError:
            match = re.search(r'\{[\s\S]*\}', text)
            if match:
                try:
                    return json.loads(match.group(0))
                except ValueError:
                    return None
            return None

    # ------------------------------------------------------------------
    # 知识库检索
    # ------------------------------------------------------------------
    @api.model
    def _search_faq(self, text, limit=5):
        """关键字 + 问题文本匹配知识库，返回按命中数排序的 FAQ 记录。"""
        if not text:
            return self.env['doubao.faq']
        plain = html2plaintext(text).lower()
        Faq = self.env['doubao.faq'].sudo()
        candidates = Faq.search([('active', '=', True)])
        scored = []
        for faq in candidates:
            score = 0
            for kw in (faq.keywords or '').replace('，', ',').split(','):
                kw = kw.strip().lower()
                if kw and kw in plain:
                    score += 2
            if faq.question and faq.question.lower() in plain:
                score += 3
            if score:
                scored.append((score, faq))
        scored.sort(key=lambda item: -item[0])
        return self.env['doubao.faq'].sudo().browse([faq.id for _s, faq in scored[:limit]])

    @api.model
    def _faq_context(self, text):
        faqs = self._search_faq(text)
        blocks = []
        for faq in faqs:
            blocks.append('Q: %s\nA: %s' % (faq.question, html2plaintext(faq.answer or '')))
        return faqs, '\n\n'.join(blocks)

    # ------------------------------------------------------------------
    # 客服答复
    # ------------------------------------------------------------------
    @api.model
    def generate_customer_reply(self, ticket):
        """生成客服答复，返回 dict(reply, confidence, need_human, matched_faq, source)。"""
        ticket.ensure_one()
        text = ticket.body or ''
        faqs, faq_ctx = self._faq_context(text)
        order_ctx = ticket._get_source_context()

        user_msg = '\n'.join([
            '客户问题：',
            html2plaintext(text)[:1200],
            '',
            '单据上下文：%s' % (order_ctx or '无'),
            '',
            '知识库参考：',
            faq_ctx or '（无匹配条目）',
        ])

        content = self._chat(
            [{'role': 'system', 'content': self._system_prompt('cs_reply', SYSTEM_PROMPT)},
             {'role': 'user', 'content': user_msg}],
            max_tokens=600,
            purpose='cs_reply',
        )
        parsed = self._parse_json(content) if content else None
        if parsed and parsed.get('reply'):
            matched = parsed.get('matched_faq') or ''
            matched_faq = faqs.filtered(lambda f: f.question == matched)[:1]
            try:
                confidence = float(parsed.get('confidence') or 0)
            except (TypeError, ValueError):
                confidence = 0.0
            return {
                'reply': parsed['reply'],
                'confidence': max(0.0, min(1.0, confidence)),
                'need_human': bool(parsed.get('need_human')),
                'matched_faq': matched_faq or (faqs[:1] if faqs else self.env['doubao.faq']),
                'source': 'llm',
            }

        # 降级：FAQ 命中直接答，否则回执模板
        if faqs:
            faq = faqs[0]
            return {
                'reply': html2plaintext(faq.answer or ''),
                'confidence': 0.55,
                'need_human': False,
                'matched_faq': faq,
                'source': 'faq',
            }
        return {
            'reply': '您好，已收到您的问题，我们已转给客服专员处理，会在 1 个工作日内回复您。',
            'confidence': 0.2,
            'need_human': True,
            'matched_faq': self.env['doubao.faq'],
            'source': 'template',
        }

    # ------------------------------------------------------------------
    # 对账结论
    # ------------------------------------------------------------------
    @api.model
    def generate_reconcile_summary(self, run):
        run.ensure_one()
        lines = run.line_ids
        top = lines.sorted(lambda l: abs(l.diff_amount or 0), reverse=True)[:15]
        detail = []
        for line in top:
            detail.append('- [%s] %s %s 期望 %.2f / 实际 %.2f / 差异 %.2f%s' % (
                line.issue_type_name,
                line.reference or '',
                line.partner_id.name or '',
                line.amount_expected or 0.0,
                line.amount_actual or 0.0,
                line.diff_amount or 0.0,
                '（%s）' % line.message if line.message else '',
            ))
        user_msg = '\n'.join([
            '对账规则：%s' % run.rule_id.name,
            '期间：%s ~ %s' % (run.date_from, run.date_to),
            '检查单据数：%s，差异条数：%s，差异金额合计：%.2f' % (
                run.checked_count, run.issue_count, run.diff_amount_total),
            '',
            '差异明细（按金额排序前 15 条）：',
            '\n'.join(detail) or '无差异',
        ])
        content = self._chat(
            [{'role': 'system', 'content': self._system_prompt('reconcile_summary', SUMMARY_PROMPT)},
             {'role': 'user', 'content': user_msg}],
            max_tokens=700,
            purpose='reconcile_summary',
        )
        if content:
            return content.strip()
        # 降级模板
        if not run.issue_count:
            return '本期共检查 %s 笔单据，未发现差异，账实一致。' % run.checked_count
        return '本期共检查 %s 笔单据，发现 %s 处差异，差异金额合计 %.2f。建议优先处理差异金额最大的条目，' \
               '确认是开票/收款时点差异还是数据错误，并在差异明细中标记处理结果。' % (
                   run.checked_count, run.issue_count, run.diff_amount_total)