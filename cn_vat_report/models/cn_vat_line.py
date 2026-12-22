# -*- coding: utf-8 -*-
from odoo import fields, models


class CnVatLine(models.Model):
    _name = 'cn.vat.line'
    _description = '增值税申报行定义'
    _order = 'section, sequence, id'
    _rec_name = 'name'

    code = fields.Char('代码', required=True, help='公式里引用的代号，如 INPUT_TAX')
    name = fields.Char('项目', required=True)
    section = fields.Selection([
        ('main', '主表'),
        ('a1', '附表一 销售'),
        ('a2', '附表二 进项'),
    ], string='所属表', required=True, default='main')
    column_no = fields.Char('栏次')
    sequence = fields.Integer('顺序', default=10)
    line_type = fields.Selection([
        ('data', '明细项'),
        ('total', '合计项'),
        ('memo', '其中项'),
    ], string='行类型', default='data', required=True)
    formula = fields.Char('计算公式',
                          help='留空则取内置计算值；可引用其它行代码，如 INPUT_TAX+PRIOR_CREDIT-INPUT_TRANSFER-REFUND')
    bucket = fields.Char('取数档位', help='附表行对应的税率档位，如 13 / 9 / 6 / 免税')
    bold = fields.Boolean('加粗', default=False)
    note = fields.Char('说明')
    active = fields.Boolean('启用', default=True)

    _code_uniq = models.Constraint('UNIQUE(code)', '行代码必须唯一')
