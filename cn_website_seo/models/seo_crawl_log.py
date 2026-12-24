# -*- coding: utf-8 -*-
import logging
import re
import time

from odoo import SUPERUSER_ID, api, fields, models

_logger = logging.getLogger(__name__)

# (正则片段, 机器人名, 家族)
BOT_RULES = [
    (r'Googlebot', 'Googlebot', '搜索引擎'),
    (r'Google-InspectionTool', 'Google-InspectionTool', '搜索引擎'),
    (r'GoogleOther', 'GoogleOther', '搜索引擎'),
    (r'bingbot|BingPreview', 'Bingbot', '搜索引擎'),
    (r'Baiduspider', 'Baiduspider', '搜索引擎'),
    (r'YisouSpider', 'YisouSpider', '搜索引擎'),
    (r'Sogou web spider|Sogou', 'Sogou', '搜索引擎'),
    (r'HaosouSpider|360Spider', '360Spider', '搜索引擎'),
    (r'YandexBot', 'YandexBot', '搜索引擎'),
    (r'DuckDuckBot', 'DuckDuckBot', '搜索引擎'),
    (r'Applebot', 'Applebot', '搜索引擎'),
    (r'GPTBot', 'GPTBot', '生成式 AI'),
    (r'OAI-SearchBot', 'OAI-SearchBot', '生成式 AI'),
    (r'ChatGPT-User', 'ChatGPT-User', '生成式 AI'),
    (r'ClaudeBot', 'ClaudeBot', '生成式 AI'),
    (r'Claude-SearchBot', 'Claude-SearchBot', '生成式 AI'),
    (r'Claude-User', 'Claude-User', '生成式 AI'),
    (r'PerplexityBot', 'PerplexityBot', '生成式 AI'),
    (r'Perplexity-User', 'Perplexity-User', '生成式 AI'),
    (r'Bytespider', 'Bytespider', '生成式 AI'),
    (r'CCBot', 'CCBot', '生成式 AI'),
    (r'Amazonbot', 'Amazonbot', '生成式 AI'),
    (r'meta-externalagent', 'meta-externalagent', '生成式 AI'),
    (r'facebookexternalhit', 'facebookexternalhit', '社交/预览'),
    (r'Twitterbot', 'Twitterbot', '社交/预览'),
    (r'LinkedInBot', 'LinkedInBot', '社交/预览'),
    (r'SemrushBot', 'SemrushBot', 'SEO 工具'),
    (r'AhrefsBot', 'AhrefsBot', 'SEO 工具'),
    (r'MJ12bot', 'MJ12bot', 'SEO 工具'),
    (r'DotBot', 'DotBot', 'SEO 工具'),
]
_COMPILED = [(re.compile(p, re.I), name, family) for p, name, family in BOT_RULES]

# 静态资源不记，避免日志被 asset 请求刷屏
SKIP_PREFIXES = ('/web/assets', '/web/content', '/web/image', '/longpolling',
                 '/static/', '/favicon', '/website/screenshot', '/web/login/static')


def detect_bot(user_agent):
    if not user_agent:
        return None, None
    for regex, name, family in _COMPILED:
        if regex.search(user_agent):
            return name, family
    return None, None


class CnSeoCrawlLog(models.Model):
    _name = 'cn.seo.crawl.log'
    _description = '爬虫抓取日志'
    _order = 'create_date desc, id desc'

    bot_name = fields.Char('机器人', index=True)
    bot_family = fields.Selection([
        ('搜索引擎', '搜索引擎'),
        ('生成式 AI', '生成式 AI'),
        ('社交/预览', '社交/预览'),
        ('SEO 工具', 'SEO 工具'),
    ], string='类别', index=True)
    user_agent = fields.Text('User-Agent')
    path = fields.Char('抓取路径', index=True)
    http_status = fields.Integer('HTTP 状态')
    status_class = fields.Selection([
        ('2xx', '2xx 成功'),
        ('3xx', '3xx 跳转'),
        ('4xx', '4xx 客户端错误'),
        ('5xx', '5xx 服务端错误'),
    ], string='状态归类', compute='_compute_status_class', store=True, index=True)
    duration_ms = fields.Integer('耗时 (ms)')
    remote_ip = fields.Char('来源 IP')
    lang = fields.Char('语言')
    website_id = fields.Many2one('website', '网站', index=True)

    @api.depends('http_status')
    def _compute_status_class(self):
        for log in self:
            status = log.http_status or 0
            if 200 <= status < 300:
                log.status_class = '2xx'
            elif 300 <= status < 400:
                log.status_class = '3xx'
            elif 400 <= status < 500:
                log.status_class = '4xx'
            elif status >= 500:
                log.status_class = '5xx'
            else:
                log.status_class = False

    # ------------------------------------------------------------------
    # 由 ir.http 钩子调用
    # ------------------------------------------------------------------
    def _cn_log_request(self, response, started, isolate=False):
        from odoo.http import request
        if not request or not getattr(request, 'db', None):
            return
        httprequest = getattr(request, 'httprequest', None)
        if httprequest is None:
            return
        path = httprequest.path or ''
        if any(path.startswith(p) for p in SKIP_PREFIXES):
            return
        user_agent = httprequest.headers.get('User-Agent') or ''
        bot_name, family = detect_bot(user_agent)
        if not bot_name:
            return
        website = None
        try:
            website = getattr(request, 'website', None)
        except Exception:
            website = None
        if website and not website.seo_track_bots:
            return
        status = getattr(response, 'status_code', None)
        if not status:
            status = getattr(response, 'status', None) or 200
        duration = int(round((time.monotonic() - started) * 1000)) if started else 0
        lang = ''
        try:
            lang = (request.env.context.get('lang') or '')[:16]
        except Exception:
            lang = ''
        vals = {
            'bot_name': bot_name,
            'bot_family': family,
            'user_agent': (user_agent or '')[:500],
            'path': path[:255],
            'http_status': int(status),
            'duration_ms': max(duration, 0),
            'remote_ip': (httprequest.remote_addr or '')[:64],
            'lang': lang,
            'website_id': website.id if website else False,
        }
        if not isolate:
            self.sudo().create(vals)
            return
        # 异常分支：主事务会被回滚，另开 cursor 立即落库
        cr = self.env.registry.cursor()
        try:
            new_env = api.Environment(cr, SUPERUSER_ID, {})
            new_env['cn.seo.crawl.log'].create(vals)
            cr.commit()
        except Exception:
            _logger.debug('cn_website_seo: 独立事务写抓取日志失败', exc_info=True)
        finally:
            cr.close()

    def action_clear_old(self):
        """只留最近 90 天，日志表不至于无限长。"""
        limit = fields.Datetime.subtract(fields.Datetime.now(), days=90)
        old = self.search([('create_date', '<', limit)])
        count = len(old)
        old.unlink()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': '清理完成',
                'message': '已删除 %d 条 90 天前的抓取记录' % count,
                'type': 'success',
            },
        }

