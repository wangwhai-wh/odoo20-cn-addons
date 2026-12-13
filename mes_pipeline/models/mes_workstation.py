# -*- coding: utf-8 -*-
from odoo import api, fields, models


class MesWorkstation(models.Model):
    _name = 'mes.workstation'
    _description = '岗位（工位）'
    _order = 'code, id'

    name = fields.Char(string='岗位名称', required=True)
    code = fields.Char(string='岗位编码', required=True, index=True)
    sequence = fields.Integer(string='顺序', default=10)
    process_ids = fields.Many2many('mes.process', 'mes_process_workstation_rel',
                                   'workstation_id', 'process_id', string='负责工序')
    user_ids = fields.Many2many('res.users', 'mes_workstation_user_rel',
                                'workstation_id', 'user_id', string='岗位人员')
    note = fields.Text(string='说明')
    active = fields.Boolean(string='启用', default=True)

    def _allowed_for_user(self, user):
        """该用户是否能在此岗位作业：技术部/主管可代操作，普通人员必须在岗位人员名单里。"""
        self.ensure_one()
        if user.has_group('mes_pipeline.group_mes_tech') or user.has_group('mes_pipeline.group_mes_manager'):
            return True
        return user in self.user_ids
