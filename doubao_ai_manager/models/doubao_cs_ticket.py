# -*- coding: utf-8 -*-
import logging
import re
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import html2plaintext

_logger = logging.getLogger(__name__)


class DoubaoTicket(models.Model):
    _name = 'doubao.cs.ticket'
    _description = 'AI 客服工单'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'
    _rec_name = 'name'

    name = fields.Char('工单号', default=lambda self: self.env['ir.sequence'].next_by_code('doubao.cs.ticket') or '/', readonly=True, copy=False)
    subject = fields.Char('主题')
    partner_id = fields.Many2one('res.partner', '客户')
    email_from = fields.Char('来信邮箱')
    body = fields.Html('客户问题')
    source = fields.Selection([
        ('mail', '客户来信'),
        ('manual', '手动创建'),
    ], default='mail', string='来源')
    source_model = fields.Char('来源单据模型')
    source_res_id = fields.Integer('来源单据 ID')
    source_name = fields.Char('来源单据', compute='_compute_source_name')
    mail_message_id = fields.Many2one('mail.message', '原始邮件', ondelete='set null', copy=False)
    state = fields.Selection([
        ('new', '新工单'),
        ('drafted', '已出草稿'),
        ('sent', '已回复'),
        ('needs_human', '待人工'),
        ('closed', '已关闭'),
    ], default='new', string='状态', tracking=True, copy=False)
    ai_reply = fields.Text('AI 答复草稿')
    ai_confidence = fields.Float('置信度', digits=(3, 2), readonly=True, copy=False)
    ai_source = fields.Selection([
        ('llm', '大模型'),
        ('faq', '知识库'),
        ('template', '模板'),
    ], string='答复来源', readonly=True, copy=False)
    matched_faq_id = fields.Many2one('doubao.faq', '命中知识库', readonly=True, copy=False)
    reply_body = fields.Text('最终回复内容')
    replied_at = fields.Datetime('回复时间', readonly=True, copy=False)
    assigned_id = fields.Many2one('res.users', '处理人', tracking=True, copy=False)
    company_id = fields.Many2one('res.company', '公司', default=lambda self: self.env.company)
    confidence_level = fields.Selection([
        ('high', '高'),
        ('mid', '中'),
        ('low', '低'),
    ], string='置信档', compute='_compute_confidence_level')
    age_hours = fields.Float('等待时长（小时）', compute='_compute_age', digits=(16, 1))
    is_stale = fields.Boolean('超时未回复', compute='_compute_age', search='_search_is_stale')

    _mail_message_unique = models.Constraint(
        'unique(mail_message_id)',
        '同一封客户来信只能生成一张工单。',
    )

    @api.depends('source_model', 'source_res_id')
    def _compute_source_name(self):
        for ticket in self:
            ticket.source_name = False
            if not ticket.source_model or ticket.source_model not in self.env:
                continue
            record = self.env[ticket.source_model].browse(ticket.source_res_id).exists()
            if record:
                ticket.source_name = record.display_name

    @api.depends('ai_confidence')
    def _compute_confidence_level(self):
        threshold = self.env['doubao.ai.service']._get_config()['auto_reply_threshold']
        for ticket in self:
            conf = ticket.ai_confidence or 0.0
            if conf >= max(threshold, 0.01):
                ticket.confidence_level = 'high'
            elif conf >= 0.5:
                ticket.confidence_level = 'mid'
            else:
                ticket.confidence_level = 'low'

    @api.model
    def _sla_hours(self):
        raw = self.env['ir.config_parameter'].sudo().get_str('doubao_ai.sla_hours') or '24'
        try:
            return max(int(float(raw)), 1)
        except ValueError:
            return 24

    @api.depends('create_date', 'state')
    def _compute_age(self):
        now = fields.Datetime.now()
        sla = self._sla_hours()
        for ticket in self:
            hours = 0.0
            if ticket.create_date and ticket.state in ('new', 'drafted', 'needs_human'):
                hours = max((now - ticket.create_date).total_seconds() / 3600.0, 0.0)
            ticket.age_hours = hours
            ticket.is_stale = hours >= sla

    @api.model
    def _search_is_stale(self, operator, value):
        sla = self._sla_hours()
        limit = fields.Datetime.now() - timedelta(hours=sla)
        # 「超时未回复」= 仍在等待处理且创建时间早于时限
        stale_domain = ['&', ('create_date', '<=', limit),
                        ('state', 'in', ('new', 'drafted', 'needs_human'))]
        if (operator == '=' and value) or (operator == '!=' and not value):
            return stale_domain
        return ['!'] + stale_domain

    # ------------------------------------------------------------------
    # 自动扫描客户来信
    # ------------------------------------------------------------------
    @api.model
    def _cron_scan_incoming(self):
        ICP = self.env['ir.config_parameter'].sudo()
        raw_models = ICP.get_str('doubao_ai.cs_models') or 'sale.order,account.move,purchase.order,project.task'
        models = [m.strip() for m in raw_models.split(',') if m.strip() and m.strip() in self.env]
        if not models:
            return False
        since = fields.Datetime.now() - timedelta(minutes=30)
        messages = self.env['mail.message'].sudo().search([
            ('message_type', '=', 'email'),
            ('model', 'in', models),
            ('create_date', '>=', since),
            ('author_id', '!=', False),
        ], order='id desc', limit=100)
        existing = self.sudo().search([('mail_message_id', 'in', messages.ids)])
        seen_ids = set(existing.mapped('mail_message_id').ids)
        todo = messages.filtered(lambda m: m.id not in seen_ids)
        created = self.env['doubao.cs.ticket']
        for msg in todo:
            partner = msg.author_id
            if partner.user_ids.filtered(lambda u: u._is_internal()):
                continue
            if not html2plaintext(msg.body or '').strip():
                continue
            ticket = self.sudo().create({
                'subject': msg.subject or '客户来信',
                'partner_id': partner.id,
                'email_from': msg.email_from or (partner.email or ''),
                'body': msg.body or '',
                'source': 'mail',
                'source_model': msg.model,
                'source_res_id': msg.res_id,
                'mail_message_id': msg.id,
                'company_id': self.env.company.id,
            })
            created |= ticket
            ticket._auto_handle()
        _logger.info('豆包AI 客服：扫描到 %s 封客户来信，新建 %s 张工单', len(messages), len(created))
        return True

    # ------------------------------------------------------------------
    # AI 处理流程
    # ------------------------------------------------------------------
    def _auto_handle(self):
        self.ensure_one()
        service = self.env['doubao.ai.service']
        cfg = service._get_config()
        mode = cfg['auto_reply_mode']
        if mode == 'off':
            return
        self.action_generate_reply()
        if self.state in ('sent', 'closed'):
            return
        threshold = cfg['auto_reply_threshold']
        if self.ai_confidence < threshold or not self.ai_reply:
            self.state = 'needs_human'
            return
        if mode == 'auto':
            self.action_send_reply()
        else:
            self.state = 'drafted'

    def action_generate_reply(self):
        self.ensure_one()
        result = self.env['doubao.ai.service'].generate_customer_reply(self)
        self.write({
            'ai_reply': result['reply'],
            'ai_confidence': result['confidence'],
            'ai_source': result['source'],
            'matched_faq_id': result['matched_faq'].id if result['matched_faq'] else False,
            'reply_body': self.reply_body or result['reply'],
        })
        if result['matched_faq']:
            result['matched_faq'].action_mark_hit()
        if result['need_human'] or result['confidence'] < 0.5:
            self.state = 'needs_human'
        elif self.state == 'new':
            self.state = 'drafted'
        return True

    def action_send_reply(self):
        self.ensure_one()
        body = (self.reply_body or self.ai_reply or '').strip()
        if not body:
            raise UserError('回复内容为空，无法发送。')
        self._post_reply(body)
        self.write({'state': 'sent', 'replied_at': fields.Datetime.now()})
        return True

    def _post_reply(self, body):
        self.ensure_one()
        html_body = Markup('<br/>'.join(escape(line) for line in body.splitlines()))
        record = self.env[self.source_model].browse(self.source_res_id) \
            if self.source_model and self.source_model in self.env else None
        if record and record.exists() and hasattr(record, 'message_post'):
            kwargs = {
                'body': html_body,
                'subject': 'Re: %s' % (self.subject or ''),
                'message_type': 'comment',
                'subtype_xmlid': 'mail.mt_comment',
            }
            if self.partner_id:
                kwargs['partner_ids'] = [self.partner_id.id]
            else:
                kwargs['outgoing_email_to'] = self.email_from
            record.message_post(**kwargs)
        else:
            mail = self.env['mail.mail'].create({
                'subject': 'Re: %s' % (self.subject or ''),
                'body_html': html_body,
                'email_to': self.email_from,
                'model': self._name,
                'res_id': self.id,
            })
            mail.send()
        self.message_post(body='AI 客服已回复客户：<br/>%s' % html_body, subtype_xmlid='mail.mt_note')

    def action_take_over(self):
        for ticket in self:
            ticket.write({'assigned_id': self.env.user.id, 'state': 'needs_human'})
        return True

    def action_regenerate_replies(self):
        """批量重出草稿：列表勾选多张工单后一次重算（已回复/已关闭的跳过）。"""
        todo = self.filtered(lambda t: t.state not in ('sent', 'closed'))
        skipped = len(self) - len(todo)
        for ticket in todo:
            ticket.action_generate_reply()
        message = '已重新生成 %s 张工单的答复草稿。' % len(todo)
        if skipped:
            message += '跳过已回复/已关闭 %s 张。' % skipped
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': 'AI 重算完成', 'message': message, 'type': 'success', 'sticky': False},
        }

    def action_mark_needs_human(self):
        self.write({'state': 'needs_human'})
        return True

    def action_save_as_faq(self):
        """把工单的问题与最终回复沉淀成知识库条目，后续同类来信可直接命中。"""
        self.ensure_one()
        answer = (self.reply_body or self.ai_reply or '').strip()
        if not answer:
            raise UserError('工单还没有回复内容，无法沉淀为知识库。')
        plain_question = html2plaintext(self.body or '').strip()
        question = (self.subject or plain_question[:40] or self.name).strip()
        keywords = [w for w in re.split(r'[\s，,。？?！!、；;：:]+', '%s %s' % (self.subject or '', plain_question[:80])) if len(w) >= 2]
        faq = self.env['doubao.faq'].sudo().create({
            'name': question[:60],
            'question': question,
            'answer': Markup('<br/>'.join(escape(line) for line in answer.splitlines())),
            'keywords': ','.join(dict.fromkeys(keywords))[:200],
            'category': '工单沉淀',
            'company_id': self.company_id.id or self.env.company.id,
        })
        self.write({'matched_faq_id': faq.id})
        self.message_post(body='已沉淀为知识库条目：%s' % faq.name, subtype_xmlid='mail.mt_note')
        return {
            'type': 'ir.actions.act_window',
            'name': '知识库条目',
            'res_model': 'doubao.faq',
            'res_id': faq.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_close(self):
        self.write({'state': 'closed'})
        return True

    def action_reset_new(self):
        self.write({'state': 'new'})
        return True

    # ------------------------------------------------------------------
    # 提示词上下文
    # ------------------------------------------------------------------
    def _get_source_context(self):
        self.ensure_one()
        if not self.source_model or self.source_model not in self.env:
            return ''
        record = self.env[self.source_model].browse(self.source_res_id).exists()
        if not record:
            return ''
        parts = ['单据：%s' % record.display_name]
        for field_name, label in (
            ('partner_id', '客户/供应商'),
            ('amount_total', '金额'),
            ('state', '状态'),
            ('payment_state', '收款状态'),
            ('invoice_status', '开票状态'),
            ('receipt_status', '收货状态'),
            ('date_order', '日期'),
            ('invoice_date_due', '到期日'),
        ):
            if field_name not in record._fields:
                continue
            value = record[field_name]
            if not value:
                continue
            if record._fields[field_name].type == 'many2one':
                value = value.display_name
            elif record._fields[field_name].type == 'monetary':
                value = '%.2f' % value
            parts.append('%s：%s' % (label, value))
        return '；'.join(parts)

