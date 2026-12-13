# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    cn_require_voucher_review = fields.Boolean(
        string='凭证需审核后才能记账',
        default=True,
        help='开启后，记账凭证必须由他人审核后才能过账（制单人不能自审）。',
    )
