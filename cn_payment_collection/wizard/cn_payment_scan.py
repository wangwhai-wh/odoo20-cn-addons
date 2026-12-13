# -*- coding: utf-8 -*-
import base64
from io import BytesIO

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..services.alipay import AlipayGateway
from ..services.wechat import WechatGateway


class CnPaymentScanWizard(models.TransientModel):
    _name = 'cn.payment.scan.wizard'
    _description = '扫码收款台'

    channel_id = fields.Many2one('cn.pay.channel', string='收款渠道', required=True)
    logo = fields.Image(string='渠道图标', related='channel_id.logo', readonly=True)
    pay_mode = fields.Selection(related='channel_id.pay_mode', string='收款方式', readonly=True)
    online_ready = fields.Boolean(related='channel_id.online_ready', string='在线支付已配置', readonly=True)
    qr_image = fields.Image(string='静态收款码', related='channel_id.qr_image', readonly=True)
    amount = fields.Monetary(string='收款金额', currency_field='currency_id', required=True)
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)
    partner_id = fields.Many2one('res.partner', string='客户')
    invoice_id = fields.Many2one('account.move', string='关联发票',
                                 domain="[('move_type', 'in', ('out_invoice', 'out_refund')), ('state', '=', 'posted')]")
    order_ref = fields.Char(string='关联单号', help='销售订单号 / 合同号，可留空')
    trade_no = fields.Char(string='交易流水号', help='从支付成功的页面抄下来，用于以后对账；可留空')
    remark = fields.Text(string='备注')
    receipt_id = fields.Many2one('cn.payment.receipt', string='已生成的收款单', readonly=True)
    message = fields.Text(string='结果', readonly=True)
    fee_hint = fields.Char(string='手续费提示', compute='_compute_fee_hint')
    online_state = fields.Selection([
        ('idle', '未下单'),
        ('pending', '等待客户支付'),
        ('paid', '已支付'),
        ('failed', '支付失败'),
    ], string='在线支付状态', default='idle', readonly=True)
    gateway_payload = fields.Text(string='支付内容', readonly=True,
                                  help='支付宝返回的收款链接 / 微信返回的 code_url')
    gateway_qr = fields.Image(string='支付二维码', max_width=800, max_height=800, readonly=True)
    notify_url = fields.Char(string='回调地址', compute='_compute_notify_url')

    @api.depends('channel_id')
    def _compute_notify_url(self):
        for wiz in self:
            channel = wiz.channel_id
            if not channel or channel.pay_mode == 'static' or not channel.notify_base_url:
                wiz.notify_url = ''
                continue
            kind = 'alipay' if channel.pay_mode == 'alipay_api' else 'wechat'
            wiz.notify_url = '%s/payment/cn/%s/notify/%s' % (
                channel.notify_base_url.rstrip('/'), kind, channel.id)

    @api.depends('amount', 'channel_id.fee_rate')
    def _compute_fee_hint(self):
        for wiz in self:
            fee = wiz.amount * (wiz.channel_id.fee_rate or 0.0) / 100.0
            if fee:
                wiz.fee_hint = '平台手续费约 %s，实际到账 %s' % (
                    wiz.currency_id.round(fee), wiz.currency_id.round(wiz.amount - fee))
            else:
                wiz.fee_hint = ''

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if 'channel_id' not in res:
            channel = self.env['cn.pay.channel'].search([('code', '=', 'alipay'), ('active', '=', True)], limit=1)
            if not channel:
                channel = self.env['cn.pay.channel'].search([('active', '=', True)], limit=1)
            res['channel_id'] = channel.id if channel else False
        return res

    # ------------------------------------------------------------------
    # 静态收款码：收银员确认
    # ------------------------------------------------------------------
    def action_confirm_scan(self):
        self.ensure_one()
        if self.amount <= 0:
            raise UserError('收款金额必须大于 0。')
        if self.receipt_id:
            raise UserError('本次收款已经登记为 %s，如需再收一笔请重新打开扫码台。' % self.receipt_id.name)
        if self.pay_mode != 'static' and not self.trade_no:
            raise UserError('该渠道走在线支付，请让客户扫码后点「刷新支付状态」自动确认；'
                            '如确需人工确认，请填写平台交易流水号。')
        receipt = self.env['cn.payment.receipt'].create({
            'channel_id': self.channel_id.id,
            'amount': self.amount,
            'partner_id': self.partner_id.id,
            'invoice_id': self.invoice_id.id,
            'order_ref': self.order_ref,
            'trade_no': self.trade_no,
            'note': self.remark,
        })
        receipt.action_confirm()
        self.write({
            'receipt_id': receipt.id,
            'message': '已登记 %s，%s %s，凭证 %s。' % (
                receipt.name, self.channel_id.name, receipt.amount,
                receipt.move_id.name or '（未生成）'),
        })
        return self._reopen()

    # ------------------------------------------------------------------
    # 在线下单：生成支付二维码
    # ------------------------------------------------------------------
    def _prepare_online_order(self):
        """校验 + 建草稿收款单 + 向平台下单，返回要写回向导的字段值。"""
        self.ensure_one()
        if self.pay_mode == 'static':
            raise UserError('该渠道是静态收款码，请直接展示收款码让客户扫。')
        if self.amount <= 0:
            raise UserError('收款金额必须大于 0。')
        if not self.channel_id.notify_base_url:
            raise UserError('请先在渠道上填写「回调地址前缀」，例如 http://192.168.10.129:8069。')
        if self.receipt_id.state == 'confirmed':
            raise UserError('这笔款已经确认过了：%s。' % self.receipt_id.name)
        receipt = self.receipt_id
        if receipt and receipt.state == 'draft' and (
                receipt.amount != self.amount or receipt.channel_id != self.channel_id):
            # 金额/渠道改了：作废旧草稿单，按新金额重新下单
            receipt.action_cancel()
            receipt = self.env['cn.payment.receipt']
        created_now = False
        if not receipt:
            receipt = self.env['cn.payment.receipt'].create({
                'channel_id': self.channel_id.id,
                'amount': self.amount,
                'partner_id': self.partner_id.id,
                'invoice_id': self.invoice_id.id,
                'order_ref': self.order_ref,
                'note': self.remark,
            })
            created_now = True
        subject = self.order_ref or ('收款 ' + receipt.name)
        try:
            if self.channel_id.pay_mode == 'alipay_api':
                result = AlipayGateway(self.channel_id).precreate(
                    receipt.name, self.amount, subject, self.notify_url)
                payload = result.get('qr_code')
            else:
                result = WechatGateway(self.channel_id).create_native(
                    receipt.name, int(round(self.amount * 100)), subject, self.notify_url)
                payload = result.get('code_url')
            if not payload:
                raise UserError('支付平台没有返回二维码内容，请检查商户配置。')
        except Exception:
            # 下单失败：本次新建的草稿单作废，避免留下无码的孤儿单据
            if created_now and receipt.state == 'draft':
                receipt.action_cancel()
            raise
        return {
            'receipt_id': receipt.id,
            'online_state': 'pending',
            'gateway_payload': payload,
            'gateway_qr': self._make_qr(payload),
            'message': '收款单 %s 已下单。请客户用%s扫码支付 %s %s。' % (
                receipt.name, self.channel_id.name, self.amount, self.currency_id.name),
        }

    def action_start_online(self):
        vals = self._prepare_online_order()
        self.write(vals)
        return self._reopen()

    @api.onchange('amount', 'channel_id')
    def _onchange_amount_auto_order(self):
        """输入金额后自动下单出码（零点击）；失败只提示，不打断录入。"""
        if self.pay_mode == 'static' or not self.amount or self.amount <= 0:
            return
        if self.receipt_id and self.receipt_id.state == 'confirmed':
            return
        if not self.online_ready:
            self.message = '该渠道还没配好在线支付参数（AppID/私钥/回调地址等），填好后输入金额会自动出码。'
            return
        if (self.receipt_id and self.receipt_id.state == 'draft'
                and self.receipt_id.channel_id == self.channel_id
                and abs(self.receipt_id.amount - self.amount) < 0.001
                and self.gateway_payload):
            return
        try:
            vals = self._prepare_online_order()
        except Exception as exc:
            self.message = '自动出码失败：%s' % str(exc).split('\n')[0]
            return
        self.receipt_id = vals['receipt_id']
        self.online_state = vals['online_state']
        self.gateway_payload = vals['gateway_payload']
        self.gateway_qr = vals['gateway_qr']
        self.message = '已自动生成支付二维码（收款单 %s）。客户支付后会自动确认收款。' % (
            self.receipt_id.name)

    def _make_qr(self, payload):
        try:
            import qrcode
        except ImportError:
            return False
        img = qrcode.make(payload)
        buf = BytesIO()
        img.save(buf, format='PNG')
        return base64.b64encode(buf.getvalue()).decode()

    # ------------------------------------------------------------------
    # 在线支付：刷新状态
    # ------------------------------------------------------------------
    def action_check_online(self):
        self.ensure_one()
        if self.pay_mode == 'static':
            raise UserError('静态收款码没有在线支付状态，请用「确认收款」。')
        if not self.receipt_id:
            raise UserError('还没有下单，请先点「生成支付二维码」。')
        receipt = self.receipt_id
        if receipt.state == 'confirmed':
            self.write({
                'online_state': 'paid',
                'message': '已收到款：%s，%s %s，凭证 %s（平台交易号 %s）。' % (
                    receipt.name, receipt.channel_id.name, receipt.amount,
                    receipt.move_id.name or '（未生成）', receipt.gateway_txn_id or receipt.trade_no or '—'),
            })
            return self._reopen()
        try:
            if receipt.channel_id.pay_mode == 'alipay_api':
                node = AlipayGateway(receipt.channel_id).query(receipt.name)
                paid = node.get('trade_status') in ('TRADE_SUCCESS', 'TRADE_FINISHED')
                txn_id = node.get('trade_no')
                paid_amount = node.get('total_amount') or receipt.amount
            else:
                node = WechatGateway(receipt.channel_id).query(receipt.name)
                paid = node.get('trade_state') == 'SUCCESS'
                txn_id = node.get('transaction_id')
                paid_amount = ((node.get('amount') or {}).get('total') or 0) / 100.0
        except UserError as exc:
            self.write({'message': '查询失败：%s\n若客户已付款，可稍后点「刷新支付状态」，或填写平台交易号后人工确认。' % exc})
            return self._reopen()
        if paid:
            ok = receipt.action_gateway_paid(txn_id, paid_amount)
            self.write({
                'online_state': 'paid' if ok else 'failed',
                'message': '支付成功：%s，凭证 %s。' % (
                    receipt.name, receipt.move_id.name or '（未生成）') if ok else
                    '平台显示已支付，但金额与收款单不一致，已拦截，请人工核对。',
            })
        else:
            self.write({'message': '平台返回：尚未支付（%s）。请客户完成扫码支付后再刷新。' % (
                node.get('trade_status') or node.get('trade_state') or '未知状态')})
        return self._reopen()

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'name': '扫码收款台',
            'res_model': 'cn.payment.scan.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_view_receipt(self):
        self.ensure_one()
        if not self.receipt_id:
            raise UserError('还没有生成收款单。')
        return {
            'type': 'ir.actions.act_window',
            'name': '收款单',
            'res_model': 'cn.payment.receipt',
            'res_id': self.receipt_id.id,
            'view_mode': 'form',
            'target': 'current',
        }
