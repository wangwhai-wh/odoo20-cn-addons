# -*- coding: utf-8 -*-
from odoo import fields, models


class CnVatTaxMap(models.Model):
    _name = 'cn.vat.tax.map'
    _description = '增值税税种归类'
    _order = 'scope, tax_id'
    _rec_name = 'tax_id'

    tax_id = fields.Many2one('account.tax', string='税种', required=True, ondelete='cascade')
    scope = fields.Selection([
        ('sale', '销项'),
        ('purchase', '进项'),
        ('transfer', '进项税额转出'),
        ('simple', '简易计税'),
        ('exempt', '免税'),
    ], string='用途', required=True, default='sale')
    bucket = fields.Char('税率档位', help='填 13 / 9 / 6 / 5 / 3 / 1 / 免税，留空按税额自动分档')
    line_code = fields.Char('申报行代码', help='可选，直接指定附表行代码，如 A1_13')
    note = fields.Char('说明')
    active = fields.Boolean('启用', default=True)

    _tax_uniq = models.Constraint('UNIQUE(tax_id)', '同一税种只能归类一次')
