# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError


MATERIAL_TYPE_SELECTION = [
    ('raw', '原材料'),
    ('component', '外购件'),
    ('auxiliary', '辅料'),
    ('packaging', '包材'),
    ('finished', '成品'),
]

LOT_CHECK_SELECTION = [
    ('pending', '待检'),
    ('passed', '合格'),
    ('concession', '让步接收'),
    ('rejected', '拒收'),
]


class MesMaterial(models.Model):
    """料：物料主数据（批次台账挂在 mes.material.lot 上）"""
    _name = 'mes.material'
    _description = '物料台账'
    _order = 'code, id'

    code = fields.Char(string='物料编码', required=True, index=True)
    name = fields.Char(string='物料名称', required=True)
    material_type = fields.Selection(MATERIAL_TYPE_SELECTION, string='物料类型',
                                     default='raw', required=True)
    spec = fields.Char(string='规格型号')
    uom_id = fields.Many2one('uom.uom', string='单位')
    product_id = fields.Many2one('product.product', string='关联产品',
                                 help='关联库存产品后，完工入库与倒扣料可复用其库存数据')
    default_supplier_id = fields.Many2one('res.partner', string='默认供应商')
    shelf_life_days = fields.Integer(string='保质期(天)',
                                     help='到货后自动推算批次失效日期；0 表示无保质期要求')
    storage_note = fields.Char(string='存储条件', help='如：常温干燥、避光、防静电、冷藏 2~8℃')
    is_key = fields.Boolean(string='关键件', help='关键件批次必须来料检合格才能投产')
    lot_ids = fields.One2many('mes.material.lot', 'material_id', string='批次')
    lot_count = fields.Integer(string='批次数', compute='_compute_lot_count')
    note = fields.Text(string='备注')
    active = fields.Boolean(string='启用', default=True)

    _code_uniq = models.Constraint('unique(code)', '物料编码不能重复')

    def _compute_lot_count(self):
        data = self.env['mes.material.lot']._read_group(
            [('material_id', 'in', self.ids)], groupby=['material_id'], aggregates=['__count'])
        mapped = {m.id: c for m, c in data}
        for rec in self:
            rec.lot_count = mapped.get(rec.id, 0)


class MesMaterialLot(models.Model):
    """料：批次台账（追溯的物理单位）"""
    _name = 'mes.material.lot'
    _description = '物料批次'
    _order = 'material_id, id desc'
    _inherit = ['mail.thread']

    name = fields.Char(string='批次号', required=True, index=True, tracking=True)
    material_id = fields.Many2one('mes.material', string='物料', required=True,
                                  ondelete='restrict', index=True)
    material_code = fields.Char(related='material_id.code', string='物料编码', store=True)
    material_is_key = fields.Boolean(related='material_id.is_key', string='关键件', store=True)
    supplier_id = fields.Many2one('res.partner', string='供应商')
    arrival_date = fields.Date(string='到货日期', default=lambda self: fields.Date.context_today(self))
    qty = fields.Float(string='到货数量', default=0.0)
    uom_id = fields.Many2one(related='material_id.uom_id', string='单位')
    location = fields.Char(string='库位')

    check_state = fields.Selection(LOT_CHECK_SELECTION, string='来料检状态',
                                   default='pending', required=True, tracking=True)
    check_note = fields.Char(string='来料检说明')

    expiry_date = fields.Date(string='失效日期', compute='_compute_expiry', store=True)
    expiry_state = fields.Selection([
        ('none', '无保质期'),
        ('valid', '在效期'),
        ('expiring', '临近失效'),
        ('expired', '已失效'),
    ], string='效期状态', compute='_compute_expiry', store=True)
    days_left = fields.Integer(string='剩余天数', compute='_compute_expiry', store=True)

    order_ids = fields.One2many('mes.order', 'lot_id', string='作为成品批次的工单', readonly=True)
    used_order_ids = fields.Many2many('mes.order', 'mes_order_material_lot_rel', 'lot_id', 'order_id',
                                      string='作为投入批次的工单', readonly=True)

    note = fields.Text(string='备注')
    active = fields.Boolean(string='启用', default=True)

    _lot_uniq = models.Constraint('unique(material_id, name)', '同一物料下批次号不能重复')

    @api.depends('arrival_date', 'material_id.shelf_life_days')
    def _compute_expiry(self):
        today = fields.Date.context_today(self)
        for rec in self:
            days = rec.material_id.shelf_life_days or 0
            if not rec.arrival_date or days <= 0:
                rec.expiry_date = False
                rec.expiry_state = 'none'
                rec.days_left = 0
                continue
            rec.expiry_date = rec.arrival_date + timedelta(days=days)
            left = (rec.expiry_date - today).days
            rec.days_left = left
            if left < 0:
                rec.expiry_state = 'expired'
            elif left <= 30:
                rec.expiry_state = 'expiring'
            else:
                rec.expiry_state = 'valid'

    def action_pass(self):
        self.write({'check_state': 'passed'})
        return True

    def action_reject(self):
        self.write({'check_state': 'rejected'})
        return True

    def action_trace(self):
        """正反向追溯：这个批次作为成品批次、或作为投入批次，分别进了哪些工单"""
        self.ensure_one()
        orders = self.env['mes.order'].search(
            ['|', ('lot_id', '=', self.id), ('material_lot_ids', 'in', self.id)])
        return {
            'type': 'ir.actions.act_window',
            'name': _('批次 %s 的追溯工单') % self.name,
            'res_model': 'mes.order',
            'view_mode': 'list,form',
            'domain': [('id', 'in', orders.ids)],
            'help': _('<p>该批次没有关联任何工单。</p>'),
        }
