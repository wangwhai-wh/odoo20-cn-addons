# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError


class CnLineSupply(models.Model):
    _name = 'cn.line.supply'
    _description = '线边物料配送单'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char('配送单号', default='/', copy=False, readonly=True, index=True)
    plan_id = fields.Many2one('mes.order', string='生产计划', required=True,
                              tracking=True, ondelete='cascade')
    workstation_id = fields.Many2one('mes.workstation', string='配送工位', required=True,
                                     tracking=True)
    process_id = fields.Many2one('mes.process', string='对应工序')
    source_location_id = fields.Many2one(
        'stock.location', string='发料库位', required=True,
        domain=[('usage', '=', 'internal')], tracking=True,
        default=lambda self: self._default_source_location())
    dest_location_id = fields.Many2one(
        'stock.location', string='线边库位', compute='_compute_dest', store=True,
        readonly=False, domain=[('usage', '=', 'internal')], tracking=True)
    delivery_user_id = fields.Many2one('res.users', string='配送人',
                                       default=lambda self: self.env.user, tracking=True)
    receiver_id = fields.Many2one('res.users', string='岗位签收人', tracking=True)
    scheduled_date = fields.Date('计划配送日', default=fields.Date.context_today, tracking=True)
    delivery_date = fields.Datetime('实际送达时间', readonly=True, copy=False)
    receive_date = fields.Datetime('岗位签收时间', readonly=True, copy=False)
    state = fields.Selection([
        ('draft', '草稿'),
        ('delivering', '配送中'),
        ('delivered', '已送达'),
        ('received', '已签收'),
        ('returned', '已退回线边'),
        ('cancel', '已取消'),
    ], string='状态', default='draft', tracking=True, copy=False)
    picking_id = fields.Many2one('stock.picking', string='配送出库单', readonly=True, copy=False)
    line_ids = fields.One2many('cn.line.supply.line', 'supply_id', string='配送明细')
    line_count = fields.Integer('明细行数', compute='_compute_stat', store=True)
    demand_total = fields.Float('需求合计', compute='_compute_stat', store=True)
    issued_total = fields.Float('实发合计', compute='_compute_stat', store=True)
    note = fields.Text('说明')
    company_id = fields.Many2one('res.company', string='公司',
                                 default=lambda self: self.env.company)

    @api.model
    def _default_source_location(self):
        return self.env.ref('cn_warehouse.loc_rm_stock', raise_if_not_found=False)

    @api.depends('workstation_id')
    def _compute_dest(self):
        for rec in self:
            rec.dest_location_id = rec.workstation_id.location_id

    @api.depends('line_ids', 'line_ids.demand_qty', 'line_ids.issued_qty')
    def _compute_stat(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)
            rec.demand_total = sum(rec.line_ids.mapped('demand_qty'))
            rec.issued_total = sum(rec.line_ids.mapped('issued_qty'))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == '/':
                vals['name'] = seq.next_by_code('cn.line.supply') or '/'
        return super().create(vals_list)

    @api.onchange('plan_id')
    def _onchange_plan(self):
        if self.plan_id and not self.process_id:
            self.process_id = self.plan_id.current_process_id

    # ---------------- 业务动作 ----------------
    def action_fill_demand(self):
        """按生产计划 BOM 展开物料需求"""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError('只有草稿状态可以生成需求明细。')
        plan = self.plan_id
        if not plan.product_id:
            raise UserError('生产计划 %s 没有成品，无法按 BOM 展开。' % plan.name)
        bom = self.env['mrp.bom'].search([
            ('product_tmpl_id', '=', plan.product_id.product_tmpl_id.id),
            ('type', '=', 'normal'),
        ], limit=1)
        if not bom:
            bom = self.env['mrp.bom'].search([
                ('product_id', '=', plan.product_id.id)], limit=1)
        if not bom:
            raise UserError('产品 %s 未维护 BOM，无法自动生成配送需求，请手工添加明细。'
                            % plan.product_id.display_name)
        factor = (plan.qty or 0.0) / (bom.product_qty or 1.0)
        lines = [(5, 0, 0)]
        for bl in bom.bom_line_ids:
            qty = bl.product_qty * factor
            if bl.uom_id and bl.uom_id != bl.product_id.uom_id:
                qty = bl.uom_id._compute_quantity(qty, bl.product_id.uom_id)
            lines.append((0, 0, {
                'product_id': bl.product_id.id,
                'demand_qty': qty,
                'issued_qty': qty,
                'note': 'BOM 单耗 %s %s × 工单 %s' % (
                    bl.product_qty, bl.uom_id.name, plan.qty),
            }))
        self.line_ids = lines
        self.message_post(body='按 BOM %s 生成 %s 行物料需求（工单 %s × %s）。' % (
            bom.display_name, len(self.line_ids), plan.name, plan.qty))
        return True

    def _cn_check_availability(self):
        Quant = self.env['stock.quant']
        short = []
        for line in self.line_ids:
            if line.issued_qty <= 0:
                continue
            onhand = sum(Quant.search([
                ('product_id', '=', line.product_id.id),
                ('location_id', '=', self.source_location_id.id),
            ]).mapped('quantity'))
            if onhand + 1e-6 < line.issued_qty:
                short.append('%s：需 %s，%s 现有 %s' % (
                    line.product_id.display_name, line.issued_qty,
                    self.source_location_id.display_name, onhand))
        if short:
            raise UserError('发料库位库存不足，不能配送：\n%s' % '\n'.join(short))

    def action_deliver(self):
        """生成内部调拨单并完成配送（仓库 → 工位线边）"""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError('只有草稿状态可以执行配送。')
        if not self.line_ids:
            raise UserError('请先「按 BOM 生成需求」或手工添加配送明细。')
        if not self.dest_location_id:
            raise UserError('工位 %s 未配置线边库位。' % self.workstation_id.display_name)
        self._cn_check_availability()
        pt = self.env.ref('cn_logistics.pt_line_issue', raise_if_not_found=False)
        if not pt:
            raise UserError('未找到「线边配送」作业类型，请升级 cn_logistics。')
        moves = [(0, 0, {
            'product_id': line.product_id.id,
            'product_uom_qty': line.issued_qty,
            'location_id': self.source_location_id.id,
            'location_dest_id': self.dest_location_id.id,
            'description_picking': '%s / %s' % (self.workstation_id.name, self.plan_id.name),
        }) for line in self.line_ids if line.issued_qty > 0]
        picking = self.env['stock.picking'].create({
            'picking_type_id': pt.id,
            'location_id': self.source_location_id.id,
            'location_dest_id': self.dest_location_id.id,
            'origin': '%s / %s' % (self.name, self.plan_id.name),
            'note': self.note,
            'move_ids': moves,
        })
        if picking.name in (False, '/', 'New') and pt.sequence_id:
            picking.name = pt.sequence_id.next_by_id()
        picking.action_confirm()
        picking.action_assign()
        for move in picking.move_ids:
            if move.move_line_ids:
                move.move_line_ids.write({'quantity': move.product_uom_qty, 'picked': True})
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
        self.write({
            'picking_id': picking.id,
            'state': 'delivered',
            'delivery_date': fields.Datetime.now(),
        })
        self.message_post(body='已配送至 %s，配送单 %s，实发合计 %s。' % (
            self.dest_location_id.display_name, picking.name, self.issued_total))
        return True

    def action_receive(self):
        self.ensure_one()
        if self.state != 'delivered':
            raise UserError('只有「已送达」的配送单可以签收。')
        self.write({'state': 'received', 'receive_date': fields.Datetime.now()})
        self.message_post(body='%s 已在岗位签收。' % (self.receiver_id.name or '岗位'))
        return True

    def action_return(self):
        """已送达但岗位不收：从线边库位反向调拨回发料库位，账实同步回冲"""
        self.ensure_one()
        if self.state != 'delivered':
            raise UserError('只有「已送达」的配送单可以退回线边。')
        pt = self.env.ref('cn_logistics.pt_line_issue', raise_if_not_found=False)
        if not pt:
            raise UserError('未找到「线边配送」作业类型，请升级 cn_logistics。')
        moves = [(0, 0, {
            'product_id': line.product_id.id,
            'product_uom_qty': line.issued_qty,
            'location_id': self.dest_location_id.id,
            'location_dest_id': self.source_location_id.id,
            'description_picking': '退回线边 %s' % self.name,
        }) for line in self.line_ids if line.issued_qty > 0]
        picking = self.env['stock.picking'].create({
            'picking_type_id': pt.id,
            'location_id': self.dest_location_id.id,
            'location_dest_id': self.source_location_id.id,
            'origin': '退回 %s' % self.name,
            'move_ids': moves,
        })
        if picking.name in (False, '/', 'New') and pt.sequence_id:
            picking.name = pt.sequence_id.next_by_id()
        picking.action_confirm()
        picking.action_assign()
        for move in picking.move_ids:
            if move.move_line_ids:
                move.move_line_ids.write({'quantity': move.product_uom_qty, 'picked': True})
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
        self.write({'state': 'returned'})
        self.message_post(body='岗位未收，已按原路退回 %s（退回单 %s），线边库存回冲。' % (
            self.source_location_id.display_name, picking.name))
        return True

    def action_cancel(self):
        for rec in self:
            if rec.state == 'received':
                raise UserError('已签收的配送单不能取消。')
            if rec.state == 'delivered':
                raise UserError('物料已配送到线边，取消会造成账实不符：请先点「退回线边」冲回库存，再取消。')
            rec.state = 'cancel'

    def action_reset_draft(self):
        for rec in self:
            if rec.state in ('delivered', 'received'):
                raise UserError('已送达或已签收的配送单不能重置为草稿。')
            rec.state = 'draft'


class CnLineSupplyLine(models.Model):
    _name = 'cn.line.supply.line'
    _description = '线边配送明细'
    _order = 'id'

    supply_id = fields.Many2one('cn.line.supply', string='配送单', required=True,
                                ondelete='cascade')
    product_id = fields.Many2one('product.product', string='物料', required=True)
    uom_id = fields.Many2one('uom.uom', string='单位', related='product_id.uom_id', store=True,
                             readonly=True)
    demand_qty = fields.Float('需求数量', digits='Product Unit of Measure')
    issued_qty = fields.Float('实发数量', digits='Product Unit of Measure', default=0.0)
    available_qty = fields.Float('发料库位现有', compute='_compute_available',
                                 digits='Product Unit of Measure')
    note = fields.Char('备注')

    @api.depends('product_id', 'supply_id.source_location_id')
    def _compute_available(self):
        Quant = self.env['stock.quant']
        for line in self:
            if not line.product_id or not line.supply_id.source_location_id:
                line.available_qty = 0.0
                continue
            line.available_qty = sum(Quant.search([
                ('product_id', '=', line.product_id.id),
                ('location_id', '=', line.supply_id.source_location_id.id),
            ]).mapped('quantity'))

