# -*- coding: utf-8 -*-
import base64
import json
import secrets
import time
import urllib.error
import urllib.request

from odoo.exceptions import UserError, ValidationError

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .crypto import rsa2_sign, rsa2_verify

WECHAT_BASE = 'https://api.mch.weixin.qq.com'
WECHAT_CREATE = '/v3/pay/transactions/native'


class WechatGateway:
    """微信支付 APIv3 Native 下单 + 回调验签/解密。"""

    def __init__(self, channel):
        self.channel = channel

    # ------------------------------------------------------------------
    # 配置
    # ------------------------------------------------------------------
    def check_config(self):
        missing = [name for name, value in (
            ('应用 AppID', self.channel.app_id),
            ('商户号', self.channel.merchant_no),
            ('商户 API 私钥', self.channel.private_key),
            ('商户证书序列号', self.channel.cert_serial_no),
        ) if not value]
        if missing:
            raise ValidationError('渠道「%s」在线收款还缺：%s' % (self.channel.name, '、'.join(missing)))

    # ------------------------------------------------------------------
    # 下单
    # ------------------------------------------------------------------
    def _auth_header(self, method, path, body):
        nonce = secrets.token_hex(16)
        timestamp = str(int(time.time()))
        message = '%s\n%s\n%s\n%s\n%s\n' % (method, path, timestamp, nonce, body)
        signature = rsa2_sign(message, self.channel.private_key)
        return ('WECHATPAY2-SHA256-RSA2048 mchid="%s",nonce_str="%s",signature="%s",'
                'timestamp="%s",serial_no="%s"' % (
                    self.channel.merchant_no, nonce, signature, timestamp,
                    self.channel.cert_serial_no))

    def create_native(self, out_trade_no, total_fen, description, notify_url):
        self.check_config()
        body = json.dumps({
            'appid': self.channel.app_id,
            'mchid': self.channel.merchant_no,
            'description': (description or '商品')[:120],
            'out_trade_no': out_trade_no,
            'notify_url': notify_url,
            'amount': {'total': int(total_fen), 'currency': 'CNY'},
        }, ensure_ascii=False, separators=(',', ':'))
        req = urllib.request.Request(
            WECHAT_BASE + WECHAT_CREATE, data=body.encode('utf-8'), method='POST',
            headers={
                'Content-Type': 'application/json',
                'Accept': 'application/json',
                'Authorization': self._auth_header('POST', WECHAT_CREATE, body),
            })
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            raise UserError('微信下单失败：HTTP %s %s' % (exc.code, exc.read().decode('utf-8', 'ignore')[:300]))
        except Exception as exc:
            raise UserError('调用微信下单失败：%s' % exc)
        return {'code_url': payload.get('code_url'), 'raw': payload}

    def query(self, out_trade_no):
        self.check_config()
        path = '/v3/pay/transactions/out-trade-no/%s?mchid=%s' % (out_trade_no, self.channel.merchant_no)
        req = urllib.request.Request(
            WECHAT_BASE + path, method='GET',
            headers={'Accept': 'application/json',
                     'Authorization': self._auth_header('GET', path, '')})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except Exception as exc:
            raise UserError('查询微信订单失败：%s' % exc)

    # ------------------------------------------------------------------
    # 回调
    # ------------------------------------------------------------------
    def verify_notify(self, headers, body):
        timestamp = headers.get('Wechatpay-Timestamp', '')
        nonce = headers.get('Wechatpay-Nonce', '')
        signature = headers.get('Wechatpay-Signature', '')
        if not (timestamp and nonce and signature):
            return False
        # 防重放：回调时间与本地时间相差不超过 5 分钟
        try:
            if abs(time.time() - int(timestamp)) > 300:
                return False
        except ValueError:
            return False
        message = '%s\n%s\n%s\n' % (timestamp, nonce, body)
        return rsa2_verify(message, signature, self.channel.platform_public_key)

    def decrypt_resource(self, resource):
        key = (self.channel.api_v3_key or '').encode('utf-8')
        if len(key) != 32:
            raise ValidationError('APIv3 密钥必须是 32 位字符。')
        ciphertext = base64.b64decode(resource.get('ciphertext', ''))
        nonce = resource.get('nonce', '').encode('utf-8')
        associated = (resource.get('associated_data') or '').encode('utf-8')
        plain = AESGCM(key).decrypt(nonce, ciphertext, associated)
        return json.loads(plain.decode('utf-8'))

