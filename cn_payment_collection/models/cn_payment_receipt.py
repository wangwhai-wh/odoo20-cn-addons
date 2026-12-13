# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class CnPaymentReceipt(models.Model):
    _name = 'cn.payment.receipt'
    _description = '收款单'
    _order = 'pay_date desc, id desc'
    _inherit = ['mail.thread']
    _check_company_auto = True

    name = fields.Char(string='收款单号', required=True, copy=False, default='/', index=True)
    partner_id = fields.Many2one('res.partner', string='客户', index=True)
    channel_id = fields.Many2one('cn.pay.channel', string='收款渠道', required=True,
                                 ondelete='restrict', index=True, check_company=True)
    company_id = fields.Many2one('res.company', string='公司', required=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', string='币种',
                                  default=lambda self: self.env.company.currency_id)
    amount = fields.Monetary(string='收款金额', currency_field='currency_id', required=True, tracking=True,
                             help='客户实际支付金额（含平台手续费前的金额）')
    fee_rate = fields.Float(string='费率(%)', related='channel_id.fee_rate', readonly=True)
    fee_amount = fields.Monetary(string='手续费', currency_field='currency_id',
                                 compute='_compute_fee', store=True)
    net_amount = fields.Monetary(string='实际到账', currency_field='currency_id',
                                 compute='_compute_fee', store=True)
    pay_date = fields.Datetime(string='收款时间', default=fields.Datetime.now, required=True)
    trade_no = fields.Char(string='交易流水号', index=True,
                           help='支付宝交易号 / 微信支付单号，用于账单自动对账')
    is_online = fields.Boolean(string='在线支付', default=False, copy=False, readonly=True,
                               help='由支付平台异步通知自动确认的收款单')
    gateway_txn_id = fields.Char(string='平台交易号', copy=False, readonly=True,
                                 help='支付宝 trade_no / 微信 transaction_id')
    order_ref = fields.Char(string='关联单号', help='销售订单号 / 合同号 / 备注单号')
    invoice_id = fields.Many2one('account.move', string='关联发票',
                                 domain="[('move_type', 'in', ('out_invoice', 'out_refund')), ('company_id', '=', company_id)]")
    invoice_payment_state = fields.Selection(related='invoice_id.payment_state', string='发票付款状态',
                                             readonly=True)
    state = fields.Selection([
        ('draft', '待确认'),
        ('confirmed', '已确认'),
        ('cancelled', '已取消'),
    ], string='状态', default='draft', tracking=True, copy=False, index=True)
    move_id = fields.Many2one('account.move', string='记账凭证', readonly=True, copy=False,
                              ondelete='set null')
    is_refund = fields.Boolean(string='退款单', default=False, copy=False)
    refund_of_id = fields.Many2one('cn.payment.receipt', string='原收款单', copy=False,
                                   domain="[('state', '=', 'confirmed'), ('is_refund', '=', False)]")
    refund_ids = fields.One2many('cn.payment.receipt', 'refund_of_id', string='退款记录')
    refunded = fields.Boolean(string='已退款', compute='_compute_refunded', store=True)
    user_id = fields.Many2one('res.users', string='经办人', default=lambda self: self.env.user, readonly=True)
    reconciled = fields.Boolean(string='已对账', default=False, copy=False, readonly=True,
                                help='账单导入后自动匹配成功或由账单生成时置为已对账')
    note = fields.Text(string='备注')

    @api.depends('amount', 'channel_id.fee_rate', 'is_refund')
    def _compute_fee(self):
        for rec in self:
            rate = 0.0 if rec.is_refund else (rec.channel_id.fee_rate or 0.0) / 100.0
            fee = rec.currency_id.round(rec.amount * rate) if rec.amount > 0 else 0.0
            rec.fee_amount = fee
            rec.net_amount = rec.amount - fee

    @api.depends('refund_ids.state')
    def _compute_refunded(self):
        for rec in self:
            rec.refunded = bool(rec.refund_ids.filtered(lambda r: r.state == 'confirmed'))

    @api.constrains('amount', 'is_refund')
    def _check_amount(self):
        for rec in self:
            if rec.amount <= 0:
                raise ValidationError('收款金额必须大于 0。')
            if rec.is_refund and not rec.refund_of_id:
                raise ValidationError('退款单必须选择原收款单。')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('cn.payment.receipt') or '/'
        return super().create(vals_list)

    def action_gateway_paid(self, txn_id, paid_amount):
        """支付平台异步通知到达后调用：核对金额并自动确认记账，幂等。"""
        self.ensure_one()
        if self.state == 'confirmed':
            return True
        if self.state != 'draft':
            return False
        if abs(self.amount - float(paid_amount or 0)) > 0.01:
            self.message_post(body='支付平台金额与收款单不一致：单据 %s，平台 %s，已拦截。' % (
                self.amount, paid_amount))
            return False
        self.write({
            'is_online': True,
            'gateway_txn_id': txn_id,
            'trade_no': self.trade_no or txn_id,
        })
        self.action_confirm()
        self.message_post(body='在线支付回调确认：平台交易号 %s' % txn_id)
        return True

    # ------------------------------------------------------------------
    # 按钮
    # ------------------------------------------------------------------
    def action_confirm(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError('只有「待确认」的收款单可以确认。')
            if rec.amount <= 0:
                raise UserError('收款金额必须大于 0。')
            if rec.invoice_id and rec.is_refund:
                raise UserError('关联发票的收款单不支持直接退款，请用发票的退款单（贷项通知）处理。')
            if rec.is_refund:
                rec._create_refund_entry()
            elif rec.invoice_id:
                rec._pay_invoice()
            else:
                rec._create_entry()
            rec.write({'state': 'confirmed'})
            rec.message_post(body='收款已确认：%s %s %s' % (
                rec.channel_id.name, rec.amount, rec.currency_id.name))
        return True

    def action_cancel(self):
        for rec in self:
            if rec.state == 'confirmed':
                raise UserError('已确认的收款单不能直接取消，请先做退款单。')
            rec.write({'state': 'cancelled'})
        return True

    def action_refund(self):
        """按原收款单生成一张退款单（红字反向分录）。"""
        self.ensure_one()
        if self.state != 'confirmed' or self.is_refund:
            raise UserError('只有已确认的正向收款单可以退款。')
        refund = self.create({
            'partner_id': self.partner_id.id,
            'channel_id': self.channel_id.id,
            'amount': self.amount,
            'company_id': self.company_id.id,
            'pay_date': fields.Datetime.now(),
            'is_refund': True,
            'refund_of_id': self.id,
            'note': '退款：%s' % (self.name),
        })
        refund.action_confirm()
        return self._action_open_receipt(refund)

    def action_view_move(self):
        self.ensure_one()
        move = self.move_id
        if not move:
            raise UserError('这张收款单还没有生成记账凭证。')
        return {
            'type': 'ir.actions.act_window',
            'name': '记账凭证',
            'res_model': 'account.move',
            'res_id': move.id,
            'view_mode': 'form',
            'target': 'current',
        }

    # ------------------------------------------------------------------
    # 记账
    # ------------------------------------------------------------------
    def _entry_vals(self, lines, ref_suffix=''):
        self.ensure_one()
        return {
            'move_type': 'entry',
            'date': self.pay_date.date(),
            'journal_id': self.channel_id.journal_id.id,
            'company_id': self.company_id.id,
            'ref': ('%s %s' % (self.name, ref_suffix)).strip(),
            'line_ids': [(0, 0, line) for line in lines],
        }

    def _create_entry(self):
        """无发票收款：借 收款科目(净额) / 借 手续费 / 贷 应收或预收。"""
        self.ensure_one()
        if not self.channel_id.journal_id:
            raise UserError('渠道「%s」没有配置收款日记账。' % self.channel_id.name)
        receipt_account = self.channel_id._get_receipt_account()
        receivable_account = self.channel_id._get_receivable_account(self.partner_id)
        lines = [{
            'account_id': receipt_account.id,
            'name': '%s %s' % (self.channel_id.name, self.order_ref or '收款'),
            'partner_id': self.partner_id.id or False,
            'debit': self.net_amount,
            'credit': 0.0,
        }, {
            'account_id': receivable_account.id,
            'name': '%s %s' % (self.channel_id.name, self.order_ref or '收款'),
            'partner_id': self.partner_id.id or False,
            'debit': 0.0,
            'credit': self.amount,
        }]
        if self.fee_amount:
            if not self.channel_id.fee_account_id:
                raise UserError('渠道「%s」有费率但没有配置手续费科目。' % self.channel_id.name)
            lines.append({
                'account_id': self.channel_id.fee_account_id.id,
                'name': '手续费 %s' % self.channel_id.name,
                'debit': self.fee_amount,
                'credit': 0.0,
            })
        move = self.env['account.move'].create(self._entry_vals(lines))
        move.with_context(cn_skip_review=True).action_post()
        self.move_id = move

    def _pay_invoice(self):
        """关联发票：走标准付款登记向导，发票自动核销；手续费另做一张凭证。"""
        self.ensure_one()
        invoice = self.invoice_id
        if invoice.state != 'posted':
            raise UserError('发票 %s 还未过账，不能登记收款。' % invoice.name)
        journal = self.channel_id.journal_id
        if not journal:
            raise UserError('渠道「%s」没有配置收款日记账。' % self.channel_id.name)
        if self.fee_amount and not self.channel_id.fee_account_id:
            raise UserError('渠道「%s」有费率但没有配置手续费科目。' % self.channel_id.name)

        inv_lines = invoice.line_ids.filtered(
            lambda l: l.account_id.account_type == 'asset_receivable'
            and l.parent_state == 'posted' and not l.reconciled)
        receivable_account = (inv_lines[:1].account_id
                              or self.channel_id._get_receivable_account(self.partner_id or invoice.partner_id))
        receipt_account = self.channel_id._get_receipt_account()
        lines = [{
            'account_id': receipt_account.id,
            'name': '%s %s' % (self.channel_id.name, invoice.name),
            'partner_id': self.partner_id.id or invoice.partner_id.id,
            'debit': self.net_amount,
            'credit': 0.0,
        }, {
            'account_id': receivable_account.id,
            'name': '收款 %s %s' % (self.channel_id.name, invoice.name),
            'partner_id': self.partner_id.id or invoice.partner_id.id,
            'debit': 0.0,
            'credit': self.amount,
        }]
        if self.fee_amount:
            lines.append({
                'account_id': self.channel_id.fee_account_id.id,
                'name': '手续费 %s' % self.channel_id.name,
                'debit': self.fee_amount,
                'credit': 0.0,
            })
        move = self.env['account.move'].create(self._entry_vals(lines))
        move.with_context(cn_skip_review=True).action_post()
        self.move_id = move

        # 与发票应收行做核销，发票付款状态自动变为 已付款/部分付款
        pay_line = move.line_ids.filtered(
            lambda l: l.account_id.account_type == 'asset_receivable' and not l.reconciled)
        if inv_lines and pay_line:
            if (inv_lines[:1].account_id != pay_line[:1].account_id):
                raise UserError('收款科目与发票应收科目不一致，无法自动核销。')
            (inv_lines + pay_line).reconcile()

    def _create_refund_entry(self):
        """退款：借 应收 / 贷 收款科目（手续费不退）。"""
        self.ensure_one()
        if not self.channel_id.journal_id:
            raise UserError('渠道「%s」没有配置收款日记账。' % self.channel_id.name)
        receipt_account = self.channel_id._get_receipt_account()
        receivable_account = self.channel_id._get_receivable_account(self.partner_id)
        move = self.env['account.move'].create(self._entry_vals([{
            'account_id': receivable_account.id,
            'name': '退款 %s' % (self.refund_of_id.name or ''),
            'partner_id': self.partner_id.id or False,
            'debit': self.amount,
            'credit': 0.0,
        }, {
            'account_id': receipt_account.id,
            'name': '退款 %s' % (self.refund_of_id.name or ''),
            'partner_id': self.partner_id.id or False,
            'debit': 0.0,
            'credit': self.amount,
        }], ref_suffix='退款'))
        move.with_context(cn_skip_review=True).action_post()
        self.move_id = move

    def _action_open_receipt(self, receipt):
        return {
            'type': 'ir.actions.act_window',
            'name': '收款单',
            'res_model': 'cn.payment.receipt',
            'res_id': receipt.id,
            'view_mode': 'form',
            'target': 'current',
        }



