# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    min_margin_rate = fields.Float(
        string='最低毛利率(%)', related='company_id.min_margin_rate',
        readonly=False, digits=(5, 2))
    block_on_loss = fields.Boolean(
        string='拦截亏本订单', related='company_id.block_on_loss', readonly=False)
    extra_cost_rate = fields.Float(
        string='附加费用率(%)', related='company_id.extra_cost_rate',
        readonly=False, digits=(5, 2))
