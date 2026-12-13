# -*- coding: utf-8 -*-
import json
import urllib.parse
import urllib.request
from datetime import datetime

from odoo.exceptions import UserError, ValidationError

from .crypto import rsa2_sign, rsa2_verify

ALIPAY_GATEWAY = 'https://openapi.alipay.com/gateway.do'


def _read_json(resp):
    """支付宝偶尔用 GBK 返回错误报文，utf-8 解不开时回退 gbk。"""
    raw = resp.read()
    for enc in ('utf-8', 'gbk'):
        try:
            return json.loads(raw.decode(enc))
        except (UnicodeDecodeError, ValueError):
            continue
    raise UserError('支付宝返回内容无法解析：%s' % raw[:120])


class AlipayGateway:
    """支付宝当面付（alipay.trade.precreate）+ 异步通知验签。"""

    def __init__(self, channel):
        self.channel = channel

    # ------------------------------------------------------------------
    # 公共参数与签名
    # ------------------------------------------------------------------
    def _common_params(self, method, notify_url):
        params = {
            'app_id': self.channel.app_id or '',
            'method': method,
            'format': 'JSON',
            'charset': 'utf-8',
            'sign_type': 'RSA2',
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'version': '1.0',
        }
        if notify_url:
            params['notify_url'] = notify_url
        return params

    @staticmethod
    def sign_content(params):
        """支付宝签名串：剔除 sign 与空值，按 key 升序 k=v&k=v。"""
        items = sorted((k, v) for k, v in params.items()
                       if k != 'sign' and v is not None and v != '')
        return '&'.join('%s=%s' % (k, v) for k, v in items)

    def sign_params(self, params):
        content = self.sign_content(params)
        return rsa2_sign(content, self.channel.private_key)

    def verify_notify(self, params):
        params = dict(params)
        sign = params.pop('sign', '')
        params.pop('sign_type', None)
        if not sign:
            return False
        return rsa2_verify(self.sign_content(params), sign, self.channel.platform_public_key)

    # ------------------------------------------------------------------
    # 下单
    # ------------------------------------------------------------------
    def precreate(self, out_trade_no, total_amount, subject, notify_url):
        self.check_config()
        biz = {
            'out_trade_no': out_trade_no,
            'total_amount': '%.2f' % total_amount,
            'subject': (subject or '商品')[:120],
            'timeout_express': '30m',
        }
        params = self._common_params('alipay.trade.precreate', notify_url)
        params['biz_content'] = json.dumps(biz, ensure_ascii=False, separators=(',', ':'))
        params['sign'] = self.sign_params(params)
        body = urllib.parse.urlencode(params).encode('utf-8')
        try:
            with urllib.request.urlopen(ALIPAY_GATEWAY, data=body, timeout=20) as resp:
                payload = _read_json(resp)
        except Exception as exc:
            raise UserError('调用支付宝当面付失败：%s' % exc)
        node = payload.get('alipay_trade_precreate_response') or {}
        if node.get('code') != '10000':
            raise UserError('支付宝下单失败：%s %s' % (node.get('code'), node.get('sub_msg') or node.get('msg')))
        return {
            'qr_code': node.get('qr_code'),
            'out_trade_no': node.get('out_trade_no') or out_trade_no,
            'raw': payload,
        }

    def query(self, out_trade_no):
        self.check_config()
        biz = {'out_trade_no': out_trade_no}
        params = self._common_params('alipay.trade.query', None)
        params['biz_content'] = json.dumps(biz, ensure_ascii=False, separators=(',', ':'))
        params['sign'] = self.sign_params(params)
        body = urllib.parse.urlencode(params).encode('utf-8')
        try:
            with urllib.request.urlopen(ALIPAY_GATEWAY, data=body, timeout=20) as resp:
                payload = _read_json(resp)
        except Exception as exc:
            raise UserError('查询支付宝订单失败：%s' % exc)
        return payload.get('alipay_trade_query_response') or {}

    def check_config(self):
        missing = [name for name, value in (
            ('应用 AppID', self.channel.app_id),
            ('应用私钥', self.channel.private_key),
        ) if not value]
        if missing:
            raise ValidationError('渠道「%s」在线收款还缺：%s' % (self.channel.name, '、'.join(missing)))

