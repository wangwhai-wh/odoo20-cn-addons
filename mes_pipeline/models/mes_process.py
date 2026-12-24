# -*- coding: utf-8 -*-
from odoo import api, fields, models


class MesProcess(models.Model):
    _name = 'mes.process'
    _description = '工序'
    _order = 'sequence, id'
    _inherit = ['mail.thread']

    name = fields.Char(string='工序名称', required=True, translate=True)
    code = fields.Char(string='工序编码', required=True, index=True)
    sequence = fields.Integer(string='顺序', default=10, help='数字越小越靠前，决定过站顺序')
    description = fields.Text(string='工艺要求', help='扫码台会显示本工序的工艺要求要点')
    workstation_ids = fields.Many2many('mes.workstation', 'mes_process_workstation_rel',
                                       'process_id', 'workstation_id', string='对应岗位')
    guide_ids = fields.One2many('mes.process.guide', 'process_id', string='工艺指南')
    guide_count = fields.Integer(string='指南数', compute='_compute_guide_count')
    require_first_piece = fields.Boolean(string='要求首件确认',
                                         help='勾选后，该工序首件未判定合格前，扫码台会拦截过站')
    active = fields.Boolean(string='启用', default=True)

    @api.depends('guide_ids')
    def _compute_guide_count(self):
        for process in self:
            process.guide_count = len(process.guide_ids)

    def _published_guide(self):
        self.ensure_one()
        return self.guide_ids.filtered(lambda g: g.state == 'published' and g.active).sorted('version', reverse=True)[:1]
