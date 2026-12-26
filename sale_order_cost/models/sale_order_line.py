# -*- coding: utf-8 -*-
from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    unit_cost = fields.Float(
        string='单位成本', digits='Product Price', default=0.0,
        help='默认取产品标准成本，可按实际采购/生产成本手工覆盖。')
    line_cost = fields.Float(
        string='行成本', compute='_compute_line_margin', store=True, digits='Product Price')
    line_margin = fields.Float(
        string='行毛利', compute='_compute_line_margin', store=True, digits='Product Price')
    line_margin_rate = fields.Float(
        string='行毛利率(%)', compute='_compute_line_margin', store=True, digits=(5, 2))

    @api.onchange('product_id')
    def _onchange_product_set_cost(self):
        for line in self:
            if line.product_id:
                line.unit_cost = line.product_id.standard_price or 0.0

    @api.depends('product_uom_qty', 'unit_cost', 'price_subtotal')
    def _compute_line_margin(self):
        for line in self:
            line.line_cost = line.product_uom_qty * line.unit_cost
            line.line_margin = line.price_subtotal - line.line_cost
            line.line_margin_rate = (
                line.line_margin / line.price_subtotal * 100.0
                if line.price_subtotal else 0.0
            )
