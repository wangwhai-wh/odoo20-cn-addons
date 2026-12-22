# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    cn_pl_line_id = fields.Many2one(
        'cn.pl.line', string='新准则利润表项目（行级）',
        domain="[('line_type', '=', 'item')]", ondelete='set null',
        help='凭证行级别的归类，优先于科目归类。用于同一科目下不同类别必须拆开的情形，'
             '例如财务费用：借款利息→利息费用（筹资）、汇兑差额→汇兑损益（经营）。')
