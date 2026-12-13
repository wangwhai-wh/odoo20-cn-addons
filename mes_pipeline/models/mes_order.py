# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError


class MesOrder(models.Model):
    _name = 'mes.order'
    _description = '流水线生产订单'
    _order = 'id desc'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(string='订单号', required=True, copy=False, default='/', index=True)
    product_id = fields.Many2one('product.product', string='产品', required=True, tracking=True)
    product_barcode = fields.Char(related='product_id.barcode', string='产品条码', store=True)
    qty = fields.Float(string='计划数量', default=1.0, required=True)
    state = fields.Selection([
        ('draft', '草稿'),
        ('in_progress', '生产中'),
        ('done', '已完工'),
        ('cancelled', '已取消'),
    ], string='状态', default='draft', tracking=True)
    line_ids = fields.One2many('mes.order.process', 'order_id', string='工序明细')
    total_count = fields.Integer(string='工序总数', compute='_compute_progress')
    done_count = fields.Integer(string='已完成工序', compute='_compute_progress')
    progress = fields.Float(string='进度(%)', compute='_compute_progress')
    current_process_id = fields.Many2one('mes.process', string='当前工序',
                                         compute='_compute_current_process', store=True)
    start_date = fields.Datetime(string='开工时间', readonly=True)
    finish_date = fields.Datetime(string='完工时间', readonly=True)
    note = fields.Text(string='备注')
    company_id = fields.Many2one('res.company', string='公司', required=True,
                                  default=lambda self: self.env.company, index='btree')
    production_picking_id = fields.Many2one('stock.picking', string='完工入库单',
                                             readonly=True, copy=False)

    @api.depends('line_ids.state', 'line_ids.process_id', 'line_ids.sequence')
    def _compute_progress(self):
        for order in self:
            lines = order.line_ids
            order.total_count = len(lines)
            order.done_count = len(lines.filtered(lambda l: l.state == 'done'))
            order.progress = (order.done_count / order.total_count * 100.0) if order.total_count else 0.0

    @api.depends('line_ids.state', 'line_ids.sequence')
    def _compute_current_process(self):
        for order in self:
            pending = order.line_ids.filtered(lambda l: l.state == 'pending').sorted('sequence')
            order.current_process_id = pending[0].process_id if pending else False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('mes.order') or '/'
        return super().create(vals_list)

    def action_start(self):
        """开工：按已启用工序的顺序生成流转明细（27 道）。"""
        for order in self:
            if order.state != 'draft':
                raise UserError('只有草稿状态的订单可以开工。')
            if not order.line_ids:
                processes = self.env['mes.process'].search([('active', '=', True)], order='sequence, id')
                if not processes:
                    raise UserError('还没有任何工序，请先在「工序与岗位」里维护。')
                order.line_ids = [(0, 0, {
                    'process_id': process.id,
                    'sequence': process.sequence,
                }) for process in processes]
            order.write({'state': 'in_progress', 'start_date': fields.Datetime.now()})
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled'})
        return True

    def _mark_done_if_finished(self):
        for order in self:
            if order.line_ids and all(l.state == 'done' for l in order.line_ids):
                order.write({'state': 'done', 'finish_date': fields.Datetime.now()})
                order._create_finished_picking()
                order._create_finished_inspection()

    # ------------------------------------------------------------------
    # 完工入库：成品入库 + 按 BOM 倒扣原材料（MES → WMS 闭环）
    # ------------------------------------------------------------------
    def _create_finished_picking(self):
        for order in self:
            if order.production_picking_id:
                continue
            picking_type = self.env['stock.picking.type'].search(
                [('code', '=', 'mrp_operation'), ('company_id', '=', order.company_id.id)], limit=1)
            if not picking_type:
                picking_type = self.env['stock.picking.type'].search(
                    [('code', '=', 'incoming'), ('company_id', '=', order.company_id.id)], limit=1)
            if not picking_type:
                continue
            stock_loc = picking_type.default_location_dest_id
            production_loc = self.env['stock.location'].search(
                [('usage', '=', 'production'),
                 ('company_id', 'in', (order.company_id.id, False))], limit=1)
            if not production_loc:
                production_loc = picking_type.default_location_src_id
            moves = [(0, 0, {
                'product_id': order.product_id.id,
                'product_uom_qty': order.qty,
                'location_id': production_loc.id,
                'location_dest_id': stock_loc.id,
                'description_picking': order.name,
            })]
            bom = self.env['mrp.bom']._bom_find(order.product_id)[order.product_id]
            if bom:
                factor = order.qty / (bom.product_qty or 1.0)
                for line in bom.bom_line_ids:
                    moves.append((0, 0, {
                        'product_id': line.product_id.id,
                        'product_uom_qty': line.product_qty * factor,
                        'location_id': stock_loc.id,
                        'location_dest_id': production_loc.id,
                        'description_picking': '%s / %s' % (order.name, line.product_id.display_name),
                    }))
            picking = self.env['stock.picking'].create({
                'picking_type_id': picking_type.id,
                'location_id': production_loc.id,
                'location_dest_id': stock_loc.id,
                'origin': order.name,
                'move_ids': moves,
            })
            picking.action_confirm()
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
            try:
                picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
            except Exception:
                pass
            order.production_picking_id = picking.id

    # ------------------------------------------------------------------
    # 完工自动建成品检验单（MES → QMS 联动，按成品检验模板生成检验项）
    # ------------------------------------------------------------------
    def _create_finished_inspection(self):
        if 'quality.inspection' not in self.env:
            return
        Inspection = self.env['quality.inspection']
        Template = self.env['quality.check.template']
        for order in self:
            if Inspection.search_count([('origin', '=', order.name),
                                        ('inspection_type', '=', 'finished')]):
                continue
            templates = Template.search([('inspection_type', '=', 'finished')], order='sequence, id')
            lines = [(0, 0, {'name': t.name, 'criterion': t.criterion or ''}) for t in templates]
            if not lines:
                lines = [(0, 0, {'name': '成品外观与功能检查',
                                 'criterion': '外观无缺陷、功能正常、随附文件齐全'})]
            try:
                Inspection.create({
                    'inspection_type': 'finished',
                    'product_id': order.product_id.id,
                    'qty': order.qty,
                    'uom_id': order.product_id.uom_id.id,
                    'origin': order.name,
                    'line_ids': lines,
                })
            except Exception:
                pass


class MesOrderProcess(models.Model):
    _name = 'mes.order.process'
    _description = '订单工序流转明细'
    _order = 'order_id, sequence, id'

    order_id = fields.Many2one('mes.order', string='生产订单', required=True, ondelete='cascade', index=True)
    process_id = fields.Many2one('mes.process', string='工序', required=True, ondelete='restrict')
    process_name = fields.Char(related='process_id.name', string='工序名称', store=True)
    sequence = fields.Integer(string='工序顺序', default=10)
    state = fields.Selection([
        ('pending', '待加工'),
        ('done', '已过站'),
        ('skipped', '已跳过'),
    ], string='状态', default='pending', required=True)
    scan_user_id = fields.Many2one('res.users', string='扫码人', readonly=True)
    scan_date = fields.Datetime(string='扫码时间', readonly=True)
    qty_ok = fields.Float(string='合格数', default=0.0)
    qty_ng = fields.Float(string='不合格数', default=0.0)
    remark = fields.Char(string='备注')

    def action_reset(self):
        """主管返工：把某道工序重置为待加工。"""
        for line in self:
            line.write({'state': 'pending', 'scan_user_id': False, 'scan_date': False})
        return True
