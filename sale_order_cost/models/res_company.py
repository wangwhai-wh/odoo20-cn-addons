# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    min_margin_rate = fields.Float(
        string='最低毛利率(%)', default=10.0, digits=(5, 2),
        help='毛利率低于该阈值的订单标记为低毛利，提醒销售复核。')
    block_on_loss = fields.Boolean(
        string='拦截亏本订单', default=True,
        help='勾选后，预计亏本的订单不能被普通销售人员确认；拥有“可忽略亏本拦截”权限的主管可放行。')
    extra_cost_rate = fields.Float(
        string='附加费用率(%)', default=0.0, digits=(5, 2),
        help='运费、包装、搬运等附加费用按订单不含税销售额的比例计提。')
