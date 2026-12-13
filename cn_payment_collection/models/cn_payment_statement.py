# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError


class CnPaymentStatement(models.Model):
    _name = 'cn.payment.statement'
    _description = '收款对账单'
    _order = 'date_from desc, id desc'

    name = fields.Char(string='对账单号', required=True, default='/', copy=False)
    channel_id = fields.Many2one('cn.pay.channel', string='收款渠道', required=True, ondelete='restrict')
    company_id = fields.Many2one('res.company', string='公司', default=lambda self: self.env.company)
    date_from = fields.Date(string='账单起始日')
    date_to = fields.Date(string='账单截止日')
    file = fields.Binary(string='账单文件', attachment=True)
    file_name = fields.Char(string='文件名')
    line_ids = fields.One2many('cn.payment.statement.line', 'statement_id', string='账单明细')
    state = fields.Selection([
        ('imported', '已导入'),
        ('matched', '已对账'),
    ], string='状态', default='imported', copy=False)
    line_count = fields.Integer(string='明细行数', compute='_compute_totals')
    total_amount = fields.Monetary(string='账单金额', compute='_compute_totals', currency_field='currency_id')
    matched_amount = fields.Monetary(string='已匹配金额', compute='_compute_totals', currency_field='currency_id')
    diff_amount = fields.Monetary(string='未匹配金额', compute='_compute_totals', currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', store=True)
    note = fields.Text(string='备注')

    @api.depends('line_ids.amount', 'line_ids.state')
    def _compute_totals(self):
        for st in self:
            st.line_count = len(st.line_ids)
            st.total_amount = sum(st.line_ids.mapped('amount'))
            st.matched_amount = sum(st.line_ids.filtered(lambda l: l.state == 'matched').mapped('amount'))
            st.diff_amount = st.total_amount - st.matched_amount

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('cn.payment.statement') or '/'
        return super().create(vals_list)

    def action_auto_match(self):
        for st in self:
            st.line_ids.filtered(lambda l: l.state == 'unmatched')._auto_match()
            if all(line.state != 'unmatched' for line in st.line_ids):
                st.state = 'matched'
        return True

    def action_mark_matched(self):
        self.write({'state': 'matched'})
        return True


class CnPaymentStatementLine(models.Model):
    _name = 'cn.payment.statement.line'
    _description = '对账单明细'
    _order = 'pay_time, id'

    statement_id = fields.Many2one('cn.payment.statement', string='对账单', required=True,
                                   ondelete='cascade', index=True)
    channel_id = fields.Many2one('cn.pay.channel', related='statement_id.channel_id', store=True)
    company_id = fields.Many2one('res.company', related='statement_id.company_id', store=True)
    trade_no = fields.Char(string='交易号', index=True)
    pay_time = fields.Datetime(string='交易时间')
    amount = fields.Monetary(string='金额', currency_field='currency_id')
    fee = fields.Monetary(string='平台手续费', currency_field='currency_id')
    counterparty = fields.Char(string='付款方')
    description = fields.Char(string='商品/备注')
    currency_id = fields.Many2one('res.currency', related='statement_id.currency_id', store=True)
    matched_receipt_id = fields.Many2one('cn.payment.receipt', string='匹配收款单', readonly=True)
    state = fields.Selection([
        ('unmatched', '未匹配'),
        ('matched', '已匹配'),
        ('ignored', '已忽略'),
    ], string='匹配状态', default='unmatched', index=True)
    raw_line = fields.Text(string='原始行')

    def _auto_match(self):
        receipt_model = self.env['cn.payment.receipt']
        for line in self:
            candidates = receipt_model.browse()
            if line.trade_no:
                candidates = receipt_model.search([
                    ('channel_id', '=', line.statement_id.channel_id.id),
                    ('trade_no', '=', line.trade_no),
                    ('state', '=', 'confirmed'),
                    ('is_refund', '=', False),
                    ('reconciled', '=', False),
                ], limit=1)
            if not candidates:
                day_start = line.pay_time.replace(hour=0, minute=0, second=0) if line.pay_time else False
                if day_start:
                    candidates = receipt_model.search([
                        ('channel_id', '=', line.statement_id.channel_id.id),
                        ('amount', '=', line.amount),
                        ('state', '=', 'confirmed'),
                        ('is_refund', '=', False),
                        ('reconciled', '=', False),
                        ('pay_date', '>=', day_start),
                        ('pay_date', '<', fields.Datetime.add(day_start, days=1)),
                    ], limit=1)
            if candidates:
                line.write({'matched_receipt_id': candidates.id, 'state': 'matched'})
                candidates.write({'reconciled': True})

    def action_create_receipt(self):
        """账单里有、系统里没登记过的流水：直接生成收款单并入账。"""
        for line in self:
            if line.state != 'unmatched':
                raise UserError('只有「未匹配」的明细可以生成收款单。')
            receipt = self.env['cn.payment.receipt'].create({
                'channel_id': line.statement_id.channel_id.id,
                'amount': line.amount,
                'pay_date': line.pay_time or fields.Datetime.now(),
                'trade_no': line.trade_no,
                'note': '由对账单 %s 导入：%s' % (line.statement_id.name, line.description or ''),
            })
            receipt.action_confirm()
            line.write({'matched_receipt_id': receipt.id, 'state': 'matched'})
            receipt.reconciled = True
        return True

    def action_ignore(self):
        self.write({'state': 'ignored'})
        return True
