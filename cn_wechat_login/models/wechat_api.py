# -*- coding: utf-8 -*-
"""微信开放平台 / 企业微信 接口封装。

只做两件事：
1. code → 用户身份（openid / unionid、userid + 姓名手机邮箱）；
2. 企业微信 access_token 缓存（内存 + 到期时间）。

所有网络请求都带超时，失败抛 UserError，由控制器转成可读页面，不把异常堆栈丢给用户。
"""
import json
import logging
import time

import requests

from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

TIMEOUT = 8
WX_TOKEN_URL = 'https://api.weixin.qq.com/sns/oauth2/access_token'
WX_USERINFO_URL = 'https://api.weixin.qq.com/sns/userinfo'
WECOM_TOKEN_URL = 'https://qyapi.weixin.qq.com/cgi-bin/gettoken'
WECOM_AUTH_URL = 'https://qyapi.weixin.qq.com/cgi-bin/auth/getuserinfo'
WECOM_USER_URL = 'https://qyapi.weixin.qq.com/cgi-bin/user/get'

# corp_id -> (access_token, expire_at)
_WECOM_TOKEN_CACHE = {}


class WechatClient:
    """一个请求生命周期内的客户端，配置从 ir.config_parameter 现取。"""

    def __init__(self, env):
        self.env = env
        self.ICP = env['ir.config_parameter'].sudo()

    def _p(self, key, default=''):
        return self.ICP.get_str('cn_wechat_login.%s' % key, default) or default

    # ------------------------------------------------------------------ 微信
    def wechat_profile(self, code):
        appid, secret = self._p('wx_appid'), self._p('wx_secret')
        if not appid or not secret:
            raise UserError('微信开放平台 AppID / AppSecret 未配置，请到 设置 → 微信登录 填写。')
        try:
            resp = requests.get(WX_TOKEN_URL, params={
                'appid': appid,
                'secret': secret,
                'code': code,
                'grant_type': 'authorization_code',
            }, timeout=TIMEOUT)
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            _logger.warning('微信 access_token 请求失败：%s', exc)
            raise UserError('连接微信开放平台失败，请稍后重试。') from exc
        if data.get('errcode'):
            _logger.warning('微信 access_token 返回错误：%s', data)
            raise UserError('微信授权失败（%s %s），可能是二维码已失效或回调域不匹配。'
                            % (data.get('errcode'), data.get('errmsg')))
        openid = data.get('openid')
        if not openid:
            raise UserError('微信未返回 openid，授权未完成。')
        unionid = data.get('unionid') or False
        nickname, headimg = False, False
        access_token = data.get('access_token')
        if access_token:
            try:
                info = requests.get(WX_USERINFO_URL, params={
                    'access_token': access_token, 'openid': openid, 'lang': 'zh_CN',
                }, timeout=TIMEOUT).json()
                nickname = info.get('nickname') or False
                headimg = info.get('headimgurl') or False
                unionid = unionid or info.get('unionid') or False
            except Exception as exc:  # noqa: BLE001
                _logger.info('微信 userinfo 读取失败（不影响登录）：%s', exc)
        return {
            'channel': 'wechat',
            'openid': openid,
            'unionid': unionid,
            'userid': False,
            'nickname': nickname,
            'headimg': headimg,
            'raw': data,
        }

    # -------------------------------------------------------------- 企业微信
    def _wecom_token(self):
        corp_id, secret = self._p('wecom_corp_id'), self._p('wecom_secret')
        if not corp_id or not secret:
            raise UserError('企业微信 CorpID / Secret 未配置，请到 设置 → 微信登录 填写。')
        cached = _WECOM_TOKEN_CACHE.get(corp_id)
        if cached and cached[1] > time.time() + 60:
            return cached[0]
        try:
            data = requests.get(WECOM_TOKEN_URL, params={
                'corpid': corp_id, 'corpsecret': secret,
            }, timeout=TIMEOUT).json()
        except Exception as exc:  # noqa: BLE001
            _logger.warning('企业微信 gettoken 失败：%s', exc)
            raise UserError('连接企业微信失败，请稍后重试。') from exc
        if data.get('errcode'):
            raise UserError('企业微信获取凭证失败（%s %s）。'
                            % (data.get('errcode'), data.get('errmsg')))
        token = data.get('access_token')
        _WECOM_TOKEN_CACHE[corp_id] = (token, time.time() + int(data.get('expires_in') or 7200))
        return token

    def wecom_profile(self, code):
        token = self._wecom_token()
        try:
            data = requests.get(WECOM_AUTH_URL, params={
                'access_token': token, 'code': code,
            }, timeout=TIMEOUT).json()
        except Exception as exc:  # noqa: BLE001
            raise UserError('企业微信 code 换身份失败，请重新扫码。') from exc
        if data.get('errcode'):
            raise UserError('企业微信授权失败（%s %s）。' % (data.get('errcode'), data.get('errmsg')))
        userid = data.get('userid') or data.get('UserId')
        if not userid:
            # 非企业成员扫码时只有 openid，无法用于登录
            raise UserError('该企业微信账号不是本企业成员，无法登录。')
        nick, mobile, email, avatar = False, False, False, False
        try:
            info = requests.get(WECOM_USER_URL, params={
                'access_token': token, 'userid': userid,
            }, timeout=TIMEOUT).json()
            nick = info.get('name') or False
            mobile = info.get('mobile') or False
            email = info.get('email') or False
            avatar = info.get('avatar') or False
        except Exception as exc:  # noqa: BLE001
            _logger.info('企业微信 user/get 失败（不影响登录）：%s', exc)
        return {
            'channel': 'wecom',
            'openid': False,
            'unionid': False,
            'userid': userid,
            'nickname': nick,
            'mobile': mobile,
            'email': email,
            'headimg': avatar,
        }

    def profile(self, channel, code):
        if channel == 'wechat':
            return self.wechat_profile(code)
        if channel == 'wecom':
            return self.wecom_profile(code)
        raise UserError('未知的登录渠道：%s' % channel)
