from odoo import fields, models


class FilingRecord(models.Model):
    _inherit = 'filing.record'

    asset_id = fields.Many2one(
        'account.asset', string='关联资产', index=True, copy=False)


class AccountAsset(models.Model):
    _inherit = 'account.asset'

    filing_record_ids = fields.One2many(
        'filing.record', 'asset_id', string='关联备案', copy=False)
