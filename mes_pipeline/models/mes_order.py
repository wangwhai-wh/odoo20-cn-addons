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
