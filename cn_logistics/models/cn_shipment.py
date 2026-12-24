# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError


class CnShipment(models.Model):
    _name = 'cn.shipment'
    _description = '成品发货登记（发货留痕）'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char('发货单号', default='/', copy=False, readonly=True, index=True)
    sale_id = fields.Many2one('sale.order', string='销售订单', required=True, tracking=True,
                              ondelete='restrict')
    partner_id = fields.Many2one('res.partner', string='收货客户',
                                 compute='_compute_partner', store=True, readonly=False,
                                 tracking=True)
    picking_id = fields.Many2one('stock.picking', string='发货出库单', readonly=True, copy=False)
    warehouse_id = fields.Many2one('stock.warehouse', string='发货仓库',
                                   default=lambda self: self._default_warehouse())
    # 物流信息
    carrier_name = fields.Char('物流公司/承运商', tracking=True)
    tracking_no = fields.Char('运单号', tracking=True, copy=False)
    vehicle_no = fields.Char('车牌号', tracking=True)
    driver_name = fields.Char('司机')
    driver_phone = fields.Char('司机电话')
    package_count = fields.Integer('件数', default=0)
    gross_weight = fields.Float('毛重(kg)', digits='Product Price')
    # 时间与签收
    ship_date = fields.Datetime('发货时间', readonly=True, copy=False, tracking=True)
    receiver_name = fields.Char('签收人')
    receiver_phone = fields.Char('签收人电话')
    receive_date = fields.Datetime('签收时间', readonly=True, copy=False)
    sign_result = fields.Selection([
        ('pending', '待签收'),
        ('ok', '正常签收'),
        ('partial', '部分签收'),
        ('rejected', '拒收/异常'),
    ], string='签收结果', default='pending', tracking=True)
    sign_note = fields.Char('签收说明')
    state = fields.Selection([
        ('draft', '草稿'),
        ('shipped', '已发货'),
        ('received', '已签收'),
        ('cancel', '已取消'),
    ], string='状态', default='draft', tracking=True, copy=False)
    note = fields.Text('备注')
    company_id = fields.Many2one('res.company', string='公司',
                                 default=lambda self: self.env.company)

    @api.model
    def _default_warehouse(self):
        return self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id), ('code', '=', 'FG')], limit=1) or \
            self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)

    @api.depends('sale_id')
    def _compute_partner(self):
        for rec in self:
            rec.partner_id = rec.sale_id.partner_shipping_id or rec.sale_id.partner_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('cn.shipment') or '/'
        return super().create(vals_list)

    # ---------------- 业务动作 ----------------
    def action_create_picking(self):
        """关联/生成成品出库单（从成品仓发货，来源销售订单）"""
        for rec in self:
            if rec.picking_id:
                raise UserError('发货单 %s 已关联出库单 %s。' % (rec.name, rec.picking_id.name))
            if rec.state != 'draft':
                raise UserError('只有草稿状态可以生成出库单。')
            picking = rec.sale_id.picking_ids.filtered(
                lambda p: p.state not in ('done', 'cancel')
                and p.picking_type_id.code == 'outgoing')[:1]
            if not picking:
                wh = rec.warehouse_id
                pt = wh.out_type_id
                if not pt:
                    raise UserError('仓库 %s 没有发货作业类型。' % wh.display_name)
                src = pt.default_location_src_id or wh.lot_stock_id
                customers = self.env.ref('stock.stock_location_customers')
                moves = [(0, 0, {
                    'product_id': sol.product_id.id,
                    'product_uom_qty': sol.product_uom_qty,
                    'location_id': src.id,
                    'location_dest_id': customers.id,
                    'sale_line_id': sol.id,
                }) for sol in rec.sale_id.order_line if sol.product_id and sol.product_uom_qty]
                if not moves:
                    raise UserError('销售订单 %s 没有可发货的明细。' % rec.sale_id.name)
                picking = self.env['stock.picking'].create({
                    'picking_type_id': pt.id,
                    'partner_id': rec.partner_id.id,
                    'location_id': src.id,
                    'location_dest_id': customers.id,
                    'origin': rec.sale_id.name,
                    'sale_id': rec.sale_id.id,
                    'move_ids': moves,
                })
                if picking.name in (False, '/', 'New') and pt.sequence_id:
                    picking.name = pt.sequence_id.next_by_id()
                picking.action_confirm()
                picking.action_assign()
            rec.picking_id = picking.id
            rec.message_post(body='关联发货出库单 %s（%s）。' % (picking.name, picking.state))
        return True

    def _cn_check_fg_stock(self, picking):
        """发货前校验成品仓可用量，防止超发/负库存出库"""
        Quant = self.env['stock.quant']
        short = []
        for move in picking.move_ids:
            if move.state == 'done':
                continue
            onhand = sum(Quant.search([
                ('product_id', '=', move.product_id.id),
                ('location_id', '=', move.location_id.id),
            ]).mapped('quantity'))
            if onhand + 1e-6 < move.product_uom_qty:
                short.append('%s：需 %s，%s 现有 %s' % (
                    move.product_id.display_name, move.product_uom_qty,
                    move.location_id.display_name, onhand))
        if short:
            raise UserError('成品库存不足，不能发货：\n%s' % '\n'.join(short))

    def action_ship(self):
        """确认发货：出库单完工 + 登记物流信息留痕"""
        for rec in self:
            if rec.state != 'draft':
                raise UserError('只有草稿状态可以确认发货。')
            if not rec.picking_id:
                raise UserError('请先生成/关联发货出库单。')
            picking = rec.picking_id
            if picking.state not in ('done', 'cancel'):
                rec._cn_check_fg_stock(picking)
                for move in picking.move_ids:
                    if move.move_line_ids:
                        move.move_line_ids.write({
                            'quantity': move.product_uom_qty, 'picked': True})
                    else:
                        self.env['stock.move.line'].create({
                            'move_id': move.id,
                            'product_id': move.product_id.id,
                            'location_id': move.location_id.id,
                            'location_dest_id': move.location_dest_id.id,
                            'quantity': move.product_uom_qty,
                            'picked': True,
                            'company_id': move.company_id.id,
                        })
                    move.picked = True
                picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
            rec.write({'state': 'shipped', 'ship_date': fields.Datetime.now()})
            rec.message_post(body='已发货：%s / 运单 %s / 车牌 %s，出库单 %s（%s）。' % (
                rec.carrier_name or '自送', rec.tracking_no or '-',
                rec.vehicle_no or '-', picking.name, picking.state))
        return True

    def action_receive(self):
        for rec in self:
            if rec.state != 'shipped':
                raise UserError('只有「已发货」可以登记签收。')
            if rec.sign_result == 'pending':
                rec.sign_result = 'ok'
            rec.write({'state': 'received', 'receive_date': fields.Datetime.now()})
            rec.message_post(body='客户签收：%s（%s）。' % (
                rec.receiver_name or rec.partner_id.name,
                dict(self._fields['sign_result'].selection).get(rec.sign_result)))
        return True

    def action_cancel(self):
        for rec in self:
            if rec.state == 'received':
                raise UserError('已签收的发货单不能取消。')
            rec.state = 'cancel'
