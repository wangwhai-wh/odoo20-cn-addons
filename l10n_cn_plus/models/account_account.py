# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountAccount(models.Model):
    _inherit = 'account.account'

    cn_pl_line_id = fields.Many2one(
        'cn.pl.line', string='新准则利润表项目',
        domain="[('line_type', '=', 'item')]", ondelete='set null',
        help='该科目默认归入的利润表项目。同一科目需要拆分时（如财务费用里的利息与汇兑），'
             '在凭证行上单独指定，行级归类优先于科目归类。')
    cn_equity_method = fields.Boolean(
        string='权益法核算投资',
        help='勾选后，本科目发生额同时计入「其中：对联营企业和合营企业的投资收益」'
             '与「其中：经营利润及以权益法核算的投资产生的收益」两个其中项。'
             '科目名含「权益法」时自动按权益法认定，无需手工勾选。')
