# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError

BAD_REASON = [
    ('appearance', '外观残次'),
    ('dimension', '尺寸超差'),
    ('material', '材质不符'),
    ('assembly', '装配/加工损坏'),
    ('incoming', '来料不合格'),
    ('expired', '过期失效'),
    ('other', '其他（备注说明）'),
]


def _cn_assign_name(picking, picking_type):
    """Odoo 20 建单时 name 保持 /，这里按作业类型序列号补单号。"""
    if picking.name in (False, '/', 'New'):
        seq = picking_type.sequence_id
        if seq:
            picking.name = seq.next_by_id()
    return picking


class CnQualityTransferWizard(models.TransientModel):
    _name = 'cn.quality.transfer.wizard'
    _description = '不良品转库'

    product_id = fields.Many2one('product.product', string='产品', required=True)
    lot_id = fields.Many2one('stock.lot', string='批次/序列号')
    qty = fields.Float('数量', required=True, default=1.0, digits='Product Unit of Measure')
    src_location_id = fields.Many2one(
        'stock.location', string='来源库位', required=True,
        domain=[('usage', '=', 'internal')])
    dest_location_id = fields.Many2one(
        'stock.location', string='转入库位', required=True,
        domain=[('usage', '=', 'internal')],
        default=lambda self: self.env.ref(
            'cn_warehouse_qc.loc_nc_stock', raise_if_not_found=False))
    reason = fields.Selection(BAD_REASON, string='不良原因', required=True, default='appearance')
    note = fields.Char('情况说明')
    picking_id = fields.Many2one('stock.picking', string='转库单', readonly=True)

    @api.onchange('product_id', 'src_location_id')
    def _onchange_product(self):
        if not self.product_id or not self.src_location_id:
            return
        quant = self.env['stock.quant'].search([
            ('product_id', '=', self.product_id.id),
            ('location_id', '=', self.src_location_id.id),
        ], limit=1)
        if quant:
            self.qty = max(quant.quantity, 0.0)

    def action_transfer(self):
        self.ensure_one()
        if self.qty <= 0:
            raise UserError('转库数量必须大于 0。')
        picking_type = self.env.ref('cn_warehouse_qc.pt_nc_int', raise_if_not_found=False)
        if not picking_type:
            raise UserError('未找到「不良品仓：内部调拨」作业类型，请先升级 cn_warehouse_qc。')
        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'location_id': self.src_location_id.id,
            'location_dest_id': self.dest_location_id.id,
            'origin': '不良品转库：%s' % dict(BAD_REASON).get(self.reason),
            'note': self.note,
            'move_ids': [(0, 0, {
                'product_id': self.product_id.id,
                'product_uom_qty': self.qty,
                'location_id': self.src_location_id.id,
                'location_dest_id': self.dest_location_id.id,
                'description_picking': self.note or '不良品转库',
            })],
        })
        _cn_assign_name(picking, picking_type)
        picking.action_confirm()
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            if self.lot_id and 'lot_ids' in move._fields:
                move.lot_ids = [(6, 0, self.lot_id.ids)]
        picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
        self.picking_id = picking.id
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'res_id': picking.id,
            'view_mode': 'form',
            'target': 'current',
        }


class CnVendorReturnWizard(models.TransientModel):
    _name = 'cn.vendor.return.wizard'
    _description = '不合格品退回供应商'

    partner_id = fields.Many2one('res.partner', string='供应商', required=True,
                                 domain=[('supplier_rank', '>', 0)])
    product_id = fields.Many2one('product.product', string='产品', required=True)
    lot_id = fields.Many2one('stock.lot', string='批次/序列号')
    qty = fields.Float('退货数量', required=True, default=1.0,
                       digits='Product Unit of Measure')
    src_location_id = fields.Many2one(
        'stock.location', string='退货出库库位', required=True,
        domain=[('usage', '=', 'internal')],
        default=lambda self: self.env.ref(
            'cn_warehouse_qc.loc_nc_return', raise_if_not_found=False))
    reason = fields.Selection(BAD_REASON, string='退货原因', required=True, default='incoming')
    origin = fields.Char('原收货单/来源单号')
    note = fields.Char('备注')
    auto_validate = fields.Boolean('生成后直接确认出库', default=True)
    picking_id = fields.Many2one('stock.picking', string='退货单', readonly=True)

    @api.onchange('product_id', 'src_location_id')
    def _onchange_product(self):
        if not self.product_id or not self.src_location_id:
            return
        quant = self.env['stock.quant'].search([
            ('product_id', '=', self.product_id.id),
            ('location_id', '=', self.src_location_id.id),
        ], limit=1)
        if quant:
            self.qty = max(quant.quantity, 0.0)

    def action_return(self):
        self.ensure_one()
        if self.qty <= 0:
            raise UserError('退货数量必须大于 0。')
        picking_type = self.env.ref('cn_warehouse_qc.pt_nc_return', raise_if_not_found=False)
        if not picking_type:
            raise UserError('未找到「不良品仓：退供应商」作业类型，请先升级 cn_warehouse_qc。')
        vendors = self.env.ref('stock.stock_location_suppliers')
        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'partner_id': self.partner_id.id,
            'location_id': self.src_location_id.id,
            'location_dest_id': vendors.id,
            'origin': self.origin or '不合格品退货',
            'note': '%s（%s）%s' % (dict(BAD_REASON).get(self.reason),
                                  self.partner_id.name, self.note or ''),
            'move_ids': [(0, 0, {
                'product_id': self.product_id.id,
                'product_uom_qty': self.qty,
                'location_id': self.src_location_id.id,
                'location_dest_id': vendors.id,
                'description_picking': '不合格品退供应商',
            })],
        })
        _cn_assign_name(picking, picking_type)
        picking.action_confirm()
        if self.auto_validate:
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
                if self.lot_id and 'lot_ids' in move._fields:
                    move.lot_ids = [(6, 0, self.lot_id.ids)]
            picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
        self.picking_id = picking.id
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'res_id': picking.id,
            'view_mode': 'form',
            'target': 'current',
        }
