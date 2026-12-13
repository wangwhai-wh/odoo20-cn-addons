# -*- coding: utf-8 -*-
import json
import logging

from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request

from ..services.alipay import AlipayGateway
from ..services.wechat import WechatGateway

_logger = logging.getLogger(__name__)


class CnPaymentNotifyController(http.Controller):
    """支付平台异步通知：验签 → 找草稿收款单 → 自动确认记账。"""

    def _channel(self, channel_id, expected_mode):
        channel = request.env['cn.pay.channel'].sudo().browse(channel_id).exists()
        if not channel or channel.pay_mode != expected_mode:
            _logger.warning('在线支付回调：渠道 %s 不存在或收款方式不匹配', channel_id)
            return None
        return channel

    def _mark_paid(self, channel, out_trade_no, paid_amount, txn_id):
        receipt = request.env['cn.payment.receipt'].sudo().search(
            [('name', '=', out_trade_no), ('channel_id', '=', channel.id)], limit=1)
        if not receipt:
            _logger.warning('在线支付回调：未找到收款单 %s（渠道 %s）', out_trade_no, channel.name)
            return False
        return receipt.action_gateway_paid(txn_id, paid_amount)

    # ------------------------------------------------------------------
    # 支付宝
    # ------------------------------------------------------------------
    @http.route('/payment/cn/alipay/notify/<int:channel_id>', type='http', auth='public',
                methods=['POST'], csrf=False, save_session=False)
    def alipay_notify(self, channel_id, **params):
        channel = self._channel(channel_id, 'alipay_api')
        if not channel:
            return request.make_response('failure', headers=[('Content-Type', 'text/plain')])
        gateway = AlipayGateway(channel)
        if not gateway.verify_notify(params):
            _logger.warning('支付宝回调验签失败：%s', params.get('out_trade_no'))
            return request.make_response('failure', headers=[('Content-Type', 'text/plain')])
        if params.get('trade_status') not in ('TRADE_SUCCESS', 'TRADE_FINISHED'):
            return request.make_response('success', headers=[('Content-Type', 'text/plain')])
        ok = self._mark_paid(channel, params.get('out_trade_no'),
                             params.get('total_amount'), params.get('trade_no'))
        request.env.cr.commit()
        return request.make_response('success' if ok else 'failure',
                                     headers=[('Content-Type', 'text/plain')])

    # ------------------------------------------------------------------
    # 微信支付
    # ------------------------------------------------------------------
    @http.route('/payment/cn/wechat/notify/<int:channel_id>', type='http', auth='public',
                methods=['POST'], csrf=False, save_session=False)
    def wechat_notify(self, channel_id, **post):
        channel = self._channel(channel_id, 'wechat_api')
        if not channel:
            return request.make_json_response({'code': 'FAIL', 'message': '渠道无效'}, status=400)
        gateway = WechatGateway(channel)
        body = request.httprequest.get_data(as_text=True)
        if not gateway.verify_notify(request.httprequest.headers, body):
            _logger.warning('微信回调验签失败：%s', body[:200])
            return request.make_json_response({'code': 'FAIL', 'message': '验签失败'}, status=401)
        try:
            event = json.loads(body)
            resource = gateway.decrypt_resource(event.get('resource') or {})
        except Exception as exc:
            _logger.warning('微信回调解密失败：%s', exc)
            return request.make_json_response({'code': 'FAIL', 'message': '解密失败'}, status=400)
        if resource.get('trade_state') != 'SUCCESS':
            return request.make_json_response({'code': 'SUCCESS', 'message': '成功'})
        total_fen = (resource.get('amount') or {}).get('total')
        ok = self._mark_paid(channel, resource.get('out_trade_no'),
                             (total_fen or 0) / 100.0, resource.get('transaction_id'))
        request.env.cr.commit()
        if not ok:
            return request.make_json_response({'code': 'FAIL', 'message': '收款单未匹配'}, status=400)
        return request.make_json_response({'code': 'SUCCESS', 'message': '成功'})

    # ------------------------------------------------------------------
    # 支付参数配置模板（管理员）
    # ------------------------------------------------------------------
    @http.route('/payment/cn/config/template', type='http', auth='user', methods=['GET'])
    def config_template(self, **kw):
        if not request.env.user.has_group('cn_payment_collection.group_cn_pay_manager'):
            raise AccessError('只有收款管理员可以下载配置模板')
        template = {
            '_comment': '把 REPLACE_ME 换成真实值；私钥可保留换行，也可用 \\n 转义。'
                        '保存为 UTF-8 JSON，在「收款管理 → 支付参数配置」上传导入。',
            'alipay': {
                'pay_mode': 'alipay_api',
                'app_id': 'REPLACE_ME_支付宝开放平台AppID',
                'private_key': 'REPLACE_ME_应用私钥PEM(-----BEGIN PRIVATE KEY-----...)',
                'platform_public_key': 'REPLACE_ME_支付宝公钥PEM(-----BEGIN PUBLIC KEY-----...)',
                'notify_base_url': 'REPLACE_ME_https://erp.example.com',
            },
            'wechat': {
                'pay_mode': 'wechat_api',
                'app_id': 'REPLACE_ME_微信应用AppID',
                'merchant_no': 'REPLACE_ME_微信支付商户号',
                'private_key': 'REPLACE_ME_商户API证书私钥PEM',
                'platform_public_key': 'REPLACE_ME_微信支付平台证书公钥PEM',
                'api_v3_key': 'REPLACE_ME_32位APIv3密钥',
                'cert_serial_no': 'REPLACE_ME_商户证书序列号',
                'notify_base_url': 'REPLACE_ME_https://erp.example.com',
            },
        }
        for code in ('alipay', 'wechat'):
            channel = request.env['cn.pay.channel'].sudo().search([('code', '=', code)], limit=1)
            if channel:
                if channel.app_id:
                    template[code]['app_id'] = channel.app_id
                if channel.merchant_no:
                    template[code]['merchant_no'] = channel.merchant_no
                if channel.notify_base_url:
                    template[code]['notify_base_url'] = channel.notify_base_url
        payload = json.dumps(template, ensure_ascii=False, indent=2)
        return request.make_response(payload, headers=[
            ('Content-Type', 'application/json; charset=utf-8'),
            ('Content-Disposition', 'attachment; filename=cn_payment_config.json'),
        ])
