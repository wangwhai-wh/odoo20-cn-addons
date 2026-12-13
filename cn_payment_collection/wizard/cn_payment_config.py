# -*- coding: utf-8 -*-
import base64
import json

from odoo import fields, models
from odoo.exceptions import UserError

_TEXT_FIELDS = ('app_id', 'merchant_no', 'notify_base_url', 'cert_serial_no',
                'api_v3_key', 'private_key', 'platform_public_key')
_PLACEHOLDER = 'REPLACE_ME'


class CnPaymentConfigImport(models.TransientModel):
    _name = 'cn.payment.config.import'
    _description = '支付参数配置文件导入'

    config_file = fields.Binary(string='配置文件（JSON）', required=True, attachment=False)
    filename = fields.Char(string='文件名')
    result = fields.Text(string='导入结果', readonly=True)

    def action_download_template(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': '/payment/cn/config/template',
            'target': 'self',
        }

    def action_import(self):
        self.ensure_one()
        if not self.config_file:
            raise UserError('请先选择填写好的 JSON 配置文件。')
        raw = self.config_file
        if hasattr(raw, 'content'):
            raw = raw.content
        elif not isinstance(raw, bytes):
            try:
                raw = base64.b64decode(raw)
            except Exception as exc:
                raise UserError('配置文件读取失败：%s' % exc)
        try:
            data = json.loads(raw.decode('utf-8-sig'))
        except Exception as exc:
            raise UserError('配置文件不是合法的 UTF-8 JSON：%s' % exc)
        if not isinstance(data, dict):
            raise UserError('配置文件最外层必须是 JSON 对象。')

        blocks = {}
        for code in ('alipay', 'wechat'):
            block = data.get(code)
            if isinstance(block, dict):
                blocks[code] = block
        if not blocks:
            raise UserError('配置里没有 alipay / wechat 段，无法导入。')

        lines, errors = [], []
        for code, block in blocks.items():
            if block.get('_disabled'):
                lines.append('%s：配置里标记 _disabled，跳过' % code)
                continue
            channel = self.env['cn.pay.channel'].sudo().search([('code', '=', code)], limit=1)
            if not channel:
                errors.append('%s：系统里没有这个渠道' % code)
                continue
            try:
                self._apply_block(channel, block)
            except UserError as exc:
                errors.append('%s：%s' % (channel.name, exc))
                continue
            channel.invalidate_recordset()
            if channel.pay_mode == 'static':
                lines.append('%s：密钥已保存，但收款方式仍是「静态收款码」，在线下单不会启用' % channel.name)
            elif channel.online_ready:
                lines.append('%s：在线参数已齐（%s），可以输金额自动出码' % (channel.name, channel.pay_mode))
            else:
                missing = self._missing(channel)
                lines.append('%s：已保存，但在线参数仍缺：%s' % (channel.name, '、'.join(missing)))

        rows = list(lines)
        if errors:
            if lines:
                rows.append('')
            rows.append('失败：')
            rows.extend(errors)
        self.result = '\n'.join(rows).strip()
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def _apply_block(self, channel, block):
        vals = {}
        mode = block.get('pay_mode')
        if mode:
            if mode not in ('static', 'alipay_api', 'wechat_api'):
                raise UserError('pay_mode 只能是 static / alipay_api / wechat_api')
            if channel.code == 'alipay' and mode == 'wechat_api':
                raise UserError('支付宝渠道不能设成微信接口')
            if channel.code == 'wechat' and mode == 'alipay_api':
                raise UserError('微信渠道不能设成支付宝接口')
            vals['pay_mode'] = mode

        for fname in _TEXT_FIELDS:
            if fname not in block:
                continue
            value = block.get(fname)
            if value in (None, ''):
                continue
            if not isinstance(value, str):
                raise UserError('字段 %s 必须是字符串' % fname)
            if _PLACEHOLDER in value.upper():
                raise UserError('字段 %s 还是 REPLACE_ME 占位，请换成真实值' % fname)
            value = value.strip()
            if fname in ('private_key', 'platform_public_key'):
                # 允许在 JSON 里用 \n 表示换行，也兼容 Windows 换行
                value = value.replace('\\n', '\n').replace('\r\n', '\n').strip()
            if fname == 'notify_base_url':
                value = value.rstrip('/')
                if not value.startswith(('http://', 'https://')):
                    raise UserError('notify_base_url 必须以 http:// 或 https:// 开头')
            if fname == 'api_v3_key' and len(value) != 32:
                raise UserError('APIv3 密钥必须是 32 个字符')
            vals[fname] = value

        if not vals:
            raise UserError('没有可写入的字段')
        channel.sudo().write(vals)

    def _missing(self, channel):
        if channel.pay_mode == 'alipay_api':
            required = ('app_id', 'private_key', 'platform_public_key', 'notify_base_url')
        else:
            required = ('app_id', 'merchant_no', 'private_key', 'platform_public_key',
                        'api_v3_key', 'cert_serial_no', 'notify_base_url')
        labels = {
            'app_id': 'AppID', 'merchant_no': '商户号', 'private_key': '应用私钥',
            'platform_public_key': '平台公钥', 'api_v3_key': 'APIv3 密钥',
            'cert_serial_no': '证书序列号', 'notify_base_url': '回调地址前缀',
        }
        return [labels[f] for f in required if not getattr(channel.sudo(), f)]
