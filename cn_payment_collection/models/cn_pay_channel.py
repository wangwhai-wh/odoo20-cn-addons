# -*- coding: utf-8 -*-
import base64
import os

from odoo import api, fields, models
from odoo.exceptions import ValidationError

_CHANNEL_ICONS = {}
_ICON_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static', 'src', 'img')


class CnPayChannel(models.Model):
    _name = 'cn.pay.channel'
    _description = '收款渠道'
    _order = 'sequence, id'

    name = fields.Char(string='渠道名称', required=True)
    code = fields.Selection([
        ('alipay', '支付宝'),
        ('wechat', '微信支付'),
        ('cash', '现金'),
        ('bank', '银行转账'),
        ('other', '其他'),
    ], string='渠道类型', required=True, default='alipay')
    sequence = fields.Integer(string='排序', default=10)
    active = fields.Boolean(string='启用', default=True)
    company_id = fields.Many2one('res.company', string='公司', required=True,
                                 default=lambda self: self.env.company)
    merchant_no = fields.Char(string='商户号', help='支付宝商户号 / 微信商户号，用于账单匹配与后续接口对接')
    pay_mode = fields.Selection([
        ('static', '静态收款码（人工确认）'),
        ('alipay_api', '支付宝当面付（在线下单+回调）'),
        ('wechat_api', '微信支付 Native（在线下单+回调）'),
    ], string='收款方式', default='static', required=True,
        help='静态码：客户扫码后由收银员确认；在线下单：系统生成订单二维码，支付回调自动确认并记账')
    notify_base_url = fields.Char(string='回调地址前缀',
                                  help='如 http://192.168.10.129:8069 ，用于拼接支付平台的异步通知地址；必须能被外网访问')
    app_id = fields.Char(string='应用 AppID', help='支付宝开放平台 AppID / 微信应用 AppID')
    private_key = fields.Text(string='应用私钥(PEM)', groups='cn_payment_collection.group_cn_pay_manager',
                              help='支付宝应用私钥，或微信商户 API 证书私钥（PKCS#8 PEM）')
    platform_public_key = fields.Text(string='平台公钥/证书公钥(PEM)',
                                      groups='cn_payment_collection.group_cn_pay_manager',
                                      help='支付宝公钥，或微信支付平台证书的公钥，用于验签回调')
    api_v3_key = fields.Char(string='APIv3 密钥', groups='cn_payment_collection.group_cn_pay_manager',
                             help='微信支付 APIv3 密钥（32 位），用于解密回调报文')
    cert_serial_no = fields.Char(string='商户证书序列号', groups='cn_payment_collection.group_cn_pay_manager',
                                 help='微信支付商户 API 证书序列号')
    online_ready = fields.Boolean(string='在线支付已配置', compute='_compute_online_ready',
                                  help='在线下单所需的 AppID、私钥、平台公钥、回调地址（微信另需商户号/证书序列号/APIv3 密钥）是否齐全')
    qr_content = fields.Char(string='收款码内容/链接',
                             help='粘贴支付宝/微信收款链接或任意二维码内容，保存后系统自动生成二维码图片；'
                                  '也可以直接上传现成的收款码图片')
    qr_image = fields.Image(string='收款二维码', max_width=1080, max_height=1080,
                            help='上传个人或商户的静态收款码图片，扫码收款台会直接展示给客户扫；'
                                 '由「收款码内容」自动生成的图片会存在这里')
    logo = fields.Image(string='渠道图标', max_width=128, max_height=128,
                        compute='_compute_logo', store=True, attachment=True, readonly=True,
                        help='支付宝/微信支付的品牌图标，列表与扫码台直接显示')
    journal_id = fields.Many2one('account.journal', string='收款日记账',
                                 domain="[('type', 'in', ('bank', 'cash')), ('company_id', '=', company_id)]")
    account_id = fields.Many2one('account.account', string='收款科目',
                                 help='资金实际进入的科目，如「其他货币资金—支付宝」；留空则用日记账默认科目')
    receivable_account_id = fields.Many2one('account.account', string='应收科目',
                                            help='无发票收款时贷记的科目（预收账款/应收账款）；留空用客户往来科目')
    fee_account_id = fields.Many2one('account.account', string='手续费科目',
                                     help='如「财务费用—手续费」；费率为 0 可不填')
    fee_rate = fields.Float(string='费率(%)', digits=(6, 4), default=0.0,
                            help='如支付宝 0.6 表示 0.6%')
    note = fields.Text(string='说明')

    receipt_ids = fields.One2many('cn.payment.receipt', 'channel_id', string='收款单')
    receipt_count = fields.Integer(string='收款笔数', compute='_compute_stats')
    total_amount = fields.Monetary(string='累计收款', compute='_compute_stats', currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', store=True)

    @api.depends('pay_mode', 'app_id', 'merchant_no', 'notify_base_url', 'private_key',
                 'platform_public_key', 'api_v3_key', 'cert_serial_no')
    def _compute_online_ready(self):
        for channel in self:
            c = channel.sudo()
            if c.pay_mode == 'alipay_api':
                ready = bool(c.app_id and c.private_key and c.platform_public_key and c.notify_base_url)
            elif c.pay_mode == 'wechat_api':
                ready = bool(c.app_id and c.merchant_no and c.private_key and c.platform_public_key
                             and c.api_v3_key and c.cert_serial_no and c.notify_base_url)
            else:
                ready = False
            channel.online_ready = ready

    @api.model
    def _channel_icon_b64(self, code):
        """读取模块内置的品牌图标（128×128 PNG），按 code 缓存。"""
        if code not in ('alipay', 'wechat'):
            return False
        if code not in _CHANNEL_ICONS:
            path = os.path.join(_ICON_DIR, '%s.png' % code)
            if not os.path.exists(path):
                _CHANNEL_ICONS[code] = False
            else:
                with open(path, 'rb') as fh:
                    _CHANNEL_ICONS[code] = base64.b64encode(fh.read()).decode('utf-8')
        return _CHANNEL_ICONS[code]

    @api.depends('code')
    def _compute_logo(self):
        for channel in self:
            channel.logo = self._channel_icon_b64(channel.code)

    @api.depends('receipt_ids.amount', 'receipt_ids.state')
    def _compute_stats(self):
        for channel in self:
            done = channel.receipt_ids.filtered(lambda r: r.state == 'confirmed')
            channel.receipt_count = len(done)
            channel.total_amount = sum(r.net_amount if not r.is_refund else -r.net_amount for r in done)

    @api.constrains('fee_rate')
    def _check_fee_rate(self):
        for channel in self:
            if channel.fee_rate < 0 or channel.fee_rate > 100:
                raise ValidationError('费率必须在 0 到 100 之间（百分数）。')

    # ------------------------------------------------------------------
    # 收款二维码自动生成
    # ------------------------------------------------------------------
    @api.model
    def _qr_image_from_content(self, content):
        """把收款链接/文本渲染成 PNG 二维码，返回 base64 字符串。"""
        try:
            import qrcode
        except ImportError:
            raise ValidationError('服务器缺少 qrcode 库，无法自动生成二维码；'
                                  '请执行 pip install qrcode[pil] 或改为直接上传图片。')
        from io import BytesIO
        import base64
        img = qrcode.make(content, box_size=10, border=2)
        buf = BytesIO()
        img.save(buf, format='PNG')
        return base64.b64encode(buf.getvalue()).decode('utf-8')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('qr_content') and not vals.get('qr_image'):
                vals['qr_image'] = self._qr_image_from_content(vals['qr_content'])
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('qr_content') and 'qr_image' not in vals:
            vals = dict(vals, qr_image=self._qr_image_from_content(vals['qr_content']))
        return super().write(vals)

    def action_generate_qr(self):
        """按「收款码内容/链接」重新生成二维码图片。"""
        for channel in self:
            if not channel.qr_content:
                raise ValidationError('请先填写「收款码内容/链接」，再生成二维码。')
            channel.qr_image = channel._qr_image_from_content(channel.qr_content)
        return True

    def _get_receipt_account(self):
        self.ensure_one()
        account = self.account_id or self.journal_id.default_account_id
        if not account:
            raise ValidationError('渠道「%s」没有配置收款科目，也没有可用的日记账默认科目。' % self.name)
        return account

    def _get_receivable_account(self, partner):
        self.ensure_one()
        if self.receivable_account_id:
            return self.receivable_account_id
        account = partner.property_account_receivable_id if partner else False
        if not account:
            account = self.env.company.partner_id.property_account_receivable_id
        if not account:
            raise ValidationError('渠道「%s」未配置应收科目，客户也没有往来科目。' % self.name)
        return account

