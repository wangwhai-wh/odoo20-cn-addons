# -*- coding: utf-8 -*-
import logging
from urllib.parse import urlencode

from odoo import api, fields, models
from odoo.exceptions import AccessDenied, UserError

_logger = logging.getLogger(__name__)


def _mask(value):
    """身份脱敏：短值整体打码，长值保留前 4 后 4。"""
    if not value:
        return False
    if len(value) <= 8:
        return value[:2] + '****'
    return '%s****%s' % (value[:4], value[-4:])


class ResUsers(models.Model):
    _inherit = 'res.users'

    # ---------------------------------------------------------------- 绑定字段
    wechat_openid = fields.Char('微信 OpenID', copy=False, index=True, readonly=True)
    wechat_unionid = fields.Char('微信 UnionID', copy=False, index=True, readonly=True)
    wechat_nickname = fields.Char('微信昵称', copy=False, readonly=True)
    wechat_bound_at = fields.Datetime('微信绑定时间', copy=False, readonly=True)
    wecom_userid = fields.Char('企业微信 UserID', copy=False, index=True, readonly=True)
    wecom_name = fields.Char('企业微信姓名', copy=False, readonly=True)
    wecom_bound_at = fields.Datetime('企业微信绑定时间', copy=False, readonly=True)
    wechat_login_allowed = fields.Boolean('允许扫码登录', default=True,
                                          help='关闭后该账号只能用密码登录，适合财务、出纳等关键岗位')

    wechat_bound = fields.Boolean('已绑定微信', compute='_compute_wechat_bound')
    wecom_bound = fields.Boolean('已绑定企业微信', compute='_compute_wechat_bound')
    wechat_state = fields.Char('微信状态', compute='_compute_wechat_bound')
    wecom_state = fields.Char('企业微信状态', compute='_compute_wechat_bound')
    wechat_openid_masked = fields.Char('微信 OpenID（脱敏）', compute='_compute_wechat_bound')
    wecom_userid_masked = fields.Char('企业微信 UserID（脱敏）', compute='_compute_wechat_bound')

    @api.depends('wechat_openid', 'wecom_userid')
    def _compute_wechat_bound(self):
        for rec in self:
            rec.wechat_bound = bool(rec.wechat_openid)
            rec.wecom_bound = bool(rec.wecom_userid)
            rec.wechat_state = '已绑定' if rec.wechat_bound else '未绑定'
            rec.wecom_state = '已绑定' if rec.wecom_bound else '未绑定'
            rec.wechat_openid_masked = _mask(rec.wechat_openid)
            rec.wecom_userid_masked = _mask(rec.wecom_userid)

    # ---------------------------------------------------------------- 认证入口
    def _check_credentials(self, credential, env):
        """支持 credential['type'] == 'wechat'：一次性令牌换会话。

        令牌由 /cn_wechat/status 在二维码被确认后创建，且只能消费一次，
        因此即使有人直接调 /web/session/authenticate 传 type=wechat，也拿不到会话。
        """
        ctype = credential.get('type')
        if ctype == 'wechat':
            sess = self.env['cn.wechat.login.session'].sudo()._consume_login_token(
                credential.get('wx_token'), self)
            if not sess:
                _logger.info('微信登录令牌无效或已使用，login=%s', self.login)
                raise AccessDenied()
            if not self.wechat_login_allowed:
                raise AccessDenied()
            self.env['cn.wechat.binding.log'].sudo()._log(
                self, sess.channel, 'demo_login' if sess.demo else 'login',
                sess.identity, ip=sess.ip, session=sess,
                note='演示模式模拟扫码' if sess.demo else '扫码登录成功',
            )
            return {'uid': self.id, 'auth_method': 'wechat', 'mfa': 'default'}

        if ctype == 'password':
            ICP = self.env['ir.config_parameter'].sudo()
            if not ICP.get_bool('cn_wechat_login.password_login', True) \
                    and not self.has_group('base.group_system'):
                self.env['cn.wechat.binding.log'].sudo()._log(
                    self, False, 'login_fail', note='密码登录已关闭，仅允许扫码登录')
                raise AccessDenied()

        return super()._check_credentials(credential, env)

    # ---------------------------------------------------------------- 解绑动作
    def _can_manage_binding(self):
        self.ensure_one()
        return self.env.user == self or self.env.user.has_group('base.group_system')

    # ------------------------------------------------------ 资料页发起绑定/换绑
    def _bind_next_url(self):
        """绑定完成后回到当前用户的资料页（后台表单）。"""
        self.ensure_one()
        return '/odoo/action-base.action_res_users/%s' % self.id

    def _open_bind(self, channel):
        self.ensure_one()
        if not self._can_manage_binding():
            raise AccessDenied()
        label = '微信' if channel == 'wechat' else '企业微信'
        bound = self.wechat_openid if channel == 'wechat' else self.wecom_userid
        if bound:
            raise UserError('该账号已绑定%s，请先点「解除绑定」，解绑后再重新扫码绑定。' % label)
        cfg = self.env['cn.wechat.login.session'].sudo()._cfg()
        enabled = cfg['wx_enabled'] if channel == 'wechat' else cfg['wecom_enabled']
        if not enabled:
            raise UserError('管理员尚未启用%s扫码登录。' % label)
        if not self.wechat_login_allowed and self.env.user == self:
            raise UserError('当前账号已关闭「允许扫码登录」，请先勾选后再绑定。')
        url = '/cn_wechat/bind/%s?%s' % (channel, urlencode({'next': self._bind_next_url(),
                                                           'u': self.id}))
        return {'type': 'ir.actions.act_url', 'url': url, 'target': 'self'}

    def action_open_bind_wechat(self):
        return self._open_bind('wechat')

    def action_open_bind_wecom(self):
        return self._open_bind('wecom')

    def action_unbind_wechat(self):
        for rec in self:
            if not rec._can_manage_binding():
                raise AccessDenied()
            if not rec.wechat_openid:
                continue
            identity = rec.wechat_openid
            rec.sudo().write({
                'wechat_openid': False, 'wechat_unionid': False,
                'wechat_nickname': False, 'wechat_bound_at': False,
            })
            self.env['cn.wechat.binding.log'].sudo()._log(rec, 'wechat', 'unbind', identity)
        return True

    def action_unbind_wecom(self):
        for rec in self:
            if not rec._can_manage_binding():
                raise AccessDenied()
            if not rec.wecom_userid:
                continue
            identity = rec.wecom_userid
            rec.sudo().write({
                'wecom_userid': False, 'wecom_name': False, 'wecom_bound_at': False,
            })
            self.env['cn.wechat.binding.log'].sudo()._log(rec, 'wecom', 'unbind', identity)
        return True
