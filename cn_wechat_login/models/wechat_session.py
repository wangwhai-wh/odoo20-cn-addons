# -*- coding: utf-8 -*-
import logging
import secrets
from datetime import timedelta
from urllib.parse import quote

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

WX_QR_URL = ('https://open.weixin.qq.com/connect/qrconnect?appid=%s&redirect_uri=%s'
             '&response_type=code&scope=snsapi_login&state=%s#wechat_redirect')
WECOM_QR_URL = ('https://open.work.weixin.qq.com/wwopen/sso/qrConnect?appid=%s&agentid=%s'
                '&redirect_uri=%s&state=%s')
CALLBACK_PATH = {'wechat': '/cn_wechat/oauth/wechat', 'wecom': '/cn_wechat/oauth/wecom'}


class CnWechatLoginSession(models.Model):
    _name = 'cn.wechat.login.session'
    _description = '微信 / 企业微信扫码登录会话'
    _order = 'create_date desc'
    _rec_name = 'token'

    token = fields.Char('会话令牌', default=lambda self: secrets.token_urlsafe(24),
                        readonly=True, index=True, copy=False)
    channel = fields.Selection([('wechat', '微信'), ('wecom', '企业微信')],
                               '渠道', required=True, readonly=True)
    purpose = fields.Selection([('login', '扫码登录'), ('bind', '账号绑定')],
                               '用途', default='login', required=True, readonly=True)
    state = fields.Selection([
        ('pending', '待扫码'),
        ('scanned', '已扫码待确认'),
        ('confirmed', '已确认'),
        ('used', '已登录'),
        ('expired', '已过期'),
        ('cancelled', '已取消'),
    ], '状态', default='pending', required=True, index=True, readonly=True)
    qr_payload = fields.Text('二维码内容', readonly=True)
    user_id = fields.Many2one('res.users', '登录用户', ondelete='cascade', readonly=True)
    bind_user_id = fields.Many2one('res.users', '绑定目标账号', ondelete='cascade', readonly=True)
    identity = fields.Char('扫码身份', readonly=True, help='微信 openid 或企业微信 userid')
    nickname = fields.Char('扫码人昵称', readonly=True)
    expires_at = fields.Datetime('有效期至', readonly=True)
    scanned_at = fields.Datetime('已扫码时间', readonly=True)
    confirmed_at = fields.Datetime('确认时间', readonly=True)
    used_at = fields.Datetime('完成登录时间', readonly=True)
    ip = fields.Char('来源 IP', readonly=True)
    user_agent = fields.Char('浏览器', readonly=True)
    demo = fields.Boolean('模拟扫码', readonly=True,
                          help='演示模式下确认的会话，日志会单独标记')

    # ------------------------------------------------------------------ 配置
    @api.model
    def _cfg(self):
        ICP = self.env['ir.config_parameter'].sudo()
        return {
            'wx_enabled': ICP.get_bool('cn_wechat_login.wx_enabled'),
            'wx_appid': ICP.get_str('cn_wechat_login.wx_appid', '') or '',
            'wx_secret': ICP.get_str('cn_wechat_login.wx_secret', '') or '',
            'wecom_enabled': ICP.get_bool('cn_wechat_login.wecom_enabled'),
            'wecom_corp_id': ICP.get_str('cn_wechat_login.wecom_corp_id', '') or '',
            'wecom_agent_id': ICP.get_str('cn_wechat_login.wecom_agent_id', '') or '',
            'wecom_secret': ICP.get_str('cn_wechat_login.wecom_secret', '') or '',
            'mode': ICP.get_str('cn_wechat_login.mode', 'oauth') or 'oauth',
            'password_login': ICP.get_bool('cn_wechat_login.password_login', True),
            'ttl': ICP.get_int('cn_wechat_login.ttl', 300) or 300,
            'base_url': (ICP.get_str('cn_wechat_login.base_url', '') or '').rstrip('/'),
        }

    @api.model
    def _login_page_config(self):
        cfg = self._cfg()
        return {
            'enabled': cfg['wx_enabled'] or cfg['wecom_enabled'],
            'wechat': cfg['wx_enabled'] and bool(cfg['wx_appid']),
            'wecom': cfg['wecom_enabled'] and bool(cfg['wecom_corp_id']),
            'demo': cfg['mode'] == 'demo',
            'password_login': cfg['password_login'],
            'ttl': cfg['ttl'],
        }

    @api.model
    def _base_url(self):
        cfg = self._cfg()
        return cfg['base_url'] or self.env['ir.config_parameter'].sudo().get_str('web.base.url', '') or ''

    # ------------------------------------------------------------ 会话生命周期
    @api.model
    def create_session(self, channel, purpose='login', bind_user=None,
                       demo=None, ip=None, user_agent=None):
        if channel not in ('wechat', 'wecom'):
            raise UserError('不支持的登录渠道。')
        cfg = self._cfg()
        if demo is None:
            demo = cfg['mode'] == 'demo'
        ttl = cfg['ttl'] if cfg['ttl'] > 0 else 300
        vals = {
            'channel': channel,
            'purpose': purpose,
            'demo': bool(demo),
            'expires_at': fields.Datetime.now() + timedelta(seconds=ttl),
            'ip': (ip or '')[:64],
            'user_agent': (user_agent or '')[:200],
        }
        if bind_user:
            vals['bind_user_id'] = bind_user.id
        sess = self.sudo().create(vals)
        sess.qr_payload = sess._build_payload(cfg)
        return sess

    def _build_payload(self, cfg):
        self.ensure_one()
        base = self._base_url()
        if self.demo:
            # 演示：二维码指向模拟手机页，方便内网把整条链路跑通
            path = '/cn_wechat/mobile/%s' % self.token
            return (base + path) if base else path
        callback = base + CALLBACK_PATH[self.channel]
        if self.channel == 'wechat':
            return WX_QR_URL % (cfg['wx_appid'], quote(callback, safe=''), self.token)
        return WECOM_QR_URL % (cfg['wecom_corp_id'], cfg['wecom_agent_id'],
                               quote(callback, safe=''), self.token)

    def _is_expired(self):
        self.ensure_one()
        return bool(self.expires_at and self.expires_at < fields.Datetime.now())

    def _touch_expired(self):
        for rec in self:
            if rec.state in ('pending', 'scanned') and rec._is_expired():
                rec.write({'state': 'expired'})

    def action_scan(self, identity=False, nickname=False):
        self.ensure_one()
        if self.state != 'pending':
            return False
        if self._is_expired():
            self.write({'state': 'expired'})
            return False
        self.write({
            'state': 'scanned',
            'identity': identity or self.identity,
            'nickname': nickname or self.nickname,
            'scanned_at': fields.Datetime.now(),
        })
        return True

    def action_confirm(self, user):
        """确认身份：登录 → 记登录用户；绑定 → 把身份写到该账号上。"""
        self.ensure_one()
        if self.state not in ('pending', 'scanned'):
            raise UserError('该二维码已失效，请刷新后重新扫码。')
        if self._is_expired():
            self.write({'state': 'expired'})
            raise UserError('二维码已过期，请刷新后重新扫码。')
        user = user.sudo()
        Log = self.env['cn.wechat.binding.log'].sudo()
        if self.purpose == 'bind':
            old = user.wechat_openid if self.channel == 'wechat' else user.wecom_userid
            user.write(self._bind_values(user))
            self.write({'state': 'confirmed', 'confirmed_at': fields.Datetime.now(),
                        'bind_user_id': user.id})
            note = self.nickname or ''
            if old and old != self.identity:
                note = '%s（覆盖原绑定 %s…）' % (note, old[:4])
            operator = self.env.user
            if operator and operator.id != user.id:
                note = ('%s，' % note if note else '') + '由 %s 代操作' % operator.name
            Log._log(user, self.channel, 'bind', self.identity,
                     ip=self.ip, session=self, note=note)
            return True
        if not user.wechat_login_allowed:
            Log._log(user, self.channel, 'login_fail', self.identity,
                     ip=self.ip, session=self, note='该账号已关闭扫码登录')
            raise UserError('该账号已关闭扫码登录，请联系管理员。')
        self.write({'state': 'confirmed', 'confirmed_at': fields.Datetime.now(),
                    'user_id': user.id})
        return True

    def _bind_values(self, user):
        """绑定前的唯一性校验：一个身份只能绑一个账号。

        微信要同时校验 openid 与 unionid：同一个人在不同 appid 下 openid 不同、
        unionid 相同，只校验 openid 会让同一个微信绑到两个 Odoo 账号，
        之后扫码登录按 unionid 回退匹配就会命中谁都不确定的多个账号。
        """
        channel = self.channel
        label = '微信' if channel == 'wechat' else '企业微信'
        identity = self.identity
        if not identity:
            raise UserError('未取到扫码身份，绑定失败。')
        unionid = self.env.context.get('unionid') or False
        Users = self.env['res.users'].sudo()

        def _conflict(field, value, what):
            other = Users.search([(field, '=', value), ('id', '!=', user.id)], limit=1)
            if other:
                raise UserError('该%s已绑定到账号「%s」（%s），请先在那边解绑，再绑定到当前账号。'
                                % (label, other.name, what))
            return other

        if channel == 'wechat':
            _conflict('wechat_openid', identity, '同一 OpenID')
            if unionid:
                _conflict('wechat_unionid', unionid, '同一微信 UnionID，多为同一人在不同应用下的另一个 OpenID')
        else:
            _conflict('wecom_userid', identity, '同一份企业微信账号')

        now = fields.Datetime.now()
        if channel == 'wechat':
            return {
                'wechat_openid': identity,
                'wechat_unionid': unionid or False,
                'wechat_nickname': self.nickname or False,
                'wechat_bound_at': now,
            }
        return {
            'wecom_userid': identity,
            'wecom_name': self.nickname or False,
            'wecom_bound_at': now,
        }

    @api.model
    def _consume_login_token(self, token, user):
        """给 res.users._check_credentials 用：一次性令牌，消费即作废。"""
        if not token:
            return False
        sess = self.sudo().search([
            ('token', '=', token),
            ('purpose', '=', 'login'),
            ('state', '=', 'confirmed'),
            ('user_id', '=', user.id),
        ], limit=1)
        if not sess:
            return False
        if sess._is_expired():
            sess.write({'state': 'expired'})
            return False
        sess.write({'state': 'used', 'used_at': fields.Datetime.now()})
        return sess

    @api.model
    def _cron_expire_sessions(self):
        stale = self.sudo().search([
            ('state', 'in', ('pending', 'scanned')),
            ('expires_at', '<', fields.Datetime.now()),
        ])
        if stale:
            stale.write({'state': 'expired'})
            _logger.info('微信扫码会话过期清理：%s 条', len(stale))
        return True

    def action_cancel(self):
        for rec in self:
            if rec.state in ('pending', 'scanned'):
                rec.write({'state': 'cancelled'})
