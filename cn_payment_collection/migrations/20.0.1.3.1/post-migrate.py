# -*- coding: utf-8 -*-
"""升级后为既有渠道补齐品牌图标（logo 为新增的存储计算字段）。"""


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['cn.pay.channel'].search([])._compute_logo()
