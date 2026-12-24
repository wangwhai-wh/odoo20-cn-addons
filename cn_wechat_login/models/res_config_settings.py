# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    wx_enabled = fields.Boolean('启用微信扫码登录',
                                config_parameter='cn_wechat_login.wx_enabled')
    wx_appid = fields.Char('微信 AppID', config_parameter='cn_wechat_login.wx_appid')
    wx_secret = fields.Char('微信 AppSecret', config_parameter='cn_wechat_login.wx_secret')

    wecom_enabled = fields.Boolean('启用企业微信扫码登录',
                                   config_parameter='cn_wechat_login.wecom_enabled')
    wecom_corp_id = fields.Char('企业微信 CorpID', config_parameter='cn_wechat_login.wecom_corp_id')
    wecom_agent_id = fields.Char('企业微信 AgentId', config_parameter='cn_wechat_login.wecom_agent_id')
    wecom_secret = fields.Char('企业微信 Secret', config_parameter='cn_wechat_login.wecom_secret')

    wx_login_mode = fields.Selection([
        ('oauth', '正式（微信/企业微信 OAuth 授权）'),
        ('demo', '演示（模拟扫码，仅测试环境）'),
    ], '登录方式', default='oauth', config_parameter='cn_wechat_login.mode')
    wx_password_login = fields.Boolean('保留账号密码登录', default=True,
                                       config_parameter='cn_wechat_login.password_login')
    wx_session_ttl = fields.Integer('二维码有效期（秒）', default=300,
                                    config_parameter='cn_wechat_login.ttl')
    wx_base_url = fields.Char('对外访问地址', config_parameter='cn_wechat_login.base_url')
