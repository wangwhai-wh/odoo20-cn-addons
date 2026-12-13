from odoo import fields, models


class FilingRecord(models.Model):
    _inherit = 'filing.record'

    sale_order_id = fields.Many2one(
        'sale.order', string='销售合同/订单', index=True, copy=False)
    purchase_order_id = fields.Many2one(
        'purchase.order', string='采购合同/订单', index=True, copy=False)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    filing_record_ids = fields.One2many(
        'filing.record', 'sale_order_id', string='关联备案', copy=False)


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    filing_record_ids = fields.One2many(
        'filing.record', 'purchase_order_id', string='关联备案', copy=False)
