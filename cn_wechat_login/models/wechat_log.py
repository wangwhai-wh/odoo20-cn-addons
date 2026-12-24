# -*- coding: utf-8 -*-
from odoo import api, fields, models


def mask(value):
    """日志里不落完整身份：保留前 4 后 4。"""
    if not value:
        return False
    value = str(value)
    if len(value) <= 10:
        return value[:3] + '***'
    return value[:4] + '****' + value[-4:]


class CnWechatBindingLog(models.Model):
    _name = 'cn.wechat.binding.log'
    _description = '微信绑定与扫码登录日志'
    _order = 'create_date desc'

    user_id = fields.Many2one('res.users', '账号', ondelete='set null', index=True)
    channel = fields.Selection([('wechat', '微信'), ('wecom', '企业微信')], '渠道', index=True)
    action = fields.Selection([
        ('bind', '绑定'),
        ('unbind', '解绑'),
        ('login', '扫码登录'),
        ('login_fail', '登录失败'),
        ('demo_login', '模拟登录'),
    ], '动作', index=True)
    identity = fields.Char('身份标识', help='脱敏后的 openid / userid')
    ip = fields.Char('来源 IP')
    note = fields.Char('备注')
    session_id = fields.Many2one('cn.wechat.login.session', '登录会话', ondelete='set null')

    @api.model
    def _log(self, user, channel, action, identity=False, ip=None, note=False, session=None):
        return self.sudo().create({
            'user_id': user.id if user else False,
            'channel': channel,
            'action': action,
            'identity': mask(identity),
            'ip': ip,
            'note': note,
            'session_id': session.id if session else False,
        })
