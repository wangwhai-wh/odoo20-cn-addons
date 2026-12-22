# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountAccount(models.Model):
    _inherit = 'account.account'

    cn_pl_line_id = fields.Many2one(
        'cn.pl.line', string='新准则利润表项目',
        domain="[('line_type', '=', 'item')]", ondelete='set null',
        help='该科目默认归入的利润表项目。同一科目需要拆分时（如财务费用里的利息与汇兑），'
             '在凭证行上单独指定，行级归类优先于科目归类。')
