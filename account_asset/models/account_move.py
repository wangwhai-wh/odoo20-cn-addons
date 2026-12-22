from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    asset_id = fields.Many2one("account.asset", string="固定资产", index=True,
                               copy=False, readonly=True)
    asset_line_id = fields.Many2one("account.asset.line", string="折旧行",
                                    copy=False, readonly=True)
