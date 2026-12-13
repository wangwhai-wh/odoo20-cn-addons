# -*- coding: utf-8 -*-
from odoo import fields, models


class DoubaoPromptTemplate(models.Model):
    _name = 'doubao.prompt.template'
    _description = '豆包提示词模板'
    _order = 'sequence, id'

    name = fields.Char('名称', required=True)
    code = fields.Char('编码', required=True, help='代码内引用，如 cs_reply、reconcile_summary')
    purpose = fields.Selection([
        ('cs_reply', '客服答复'),
        ('reconcile_summary', '对账结论'),
        ('other', '其他'),
    ], string='用途', default='cs_reply', required=True)
    system_prompt = fields.Text('系统提示词', required=True)
    sequence = fields.Integer('排序', default=10)
    active = fields.Boolean('启用', default=True)
    note = fields.Text('维护说明')
    company_id = fields.Many2one('res.company', '公司', default=lambda self: self.env.company)

    _code_unique = models.Constraint(
        'unique(code)',
        '提示词模板编码必须唯一（代码按编码取用）。',
    )