from odoo import api, fields, models


class AccountAssetCategory(models.Model):
    _name = "account.asset.category"
    _description = "固定资产类别"
    _order = "code, id"

    name = fields.Char(string="类别名称", required=True, translate=True)
    code = fields.Char(string="类别编码")
    company_id = fields.Many2one(
        "res.company", string="公司", required=True, index=True,
        default=lambda self: self.env.company)
    method = fields.Selection(
        [("linear", "直线法"), ("declining", "双倍余额递减法")],
        string="折旧方法", default="linear", required=True)
    method_number = fields.Integer(string="折旧期数", default=60, required=True,
                                   help="总折旧期数。按月计提时 60 期 = 5 年。")
    method_period = fields.Selection(
        [("1", "按月"), ("3", "按季"), ("12", "按年")],
        string="计提频率", default="1", required=True)
    account_asset_id = fields.Many2one(
        "account.account", string="固定资产科目",
        domain="[('account_type', '=', 'asset_fixed')]")
    account_depreciation_id = fields.Many2one(
        "account.account", string="累计折旧科目",
        domain="[('account_type', 'in', ('asset_fixed', 'liability_non_current'))]")
    account_depreciation_expense_id = fields.Many2one(
        "account.account", string="折旧费用科目",
        domain="[('account_type', 'in', ('expense', 'expense_direct_cost'))]")
    journal_id = fields.Many2one(
        "account.journal", string="折旧日记账",
        domain="[('type', '=', 'general')]")
    asset_ids = fields.One2many("account.asset", "category_id", string="资产")
    asset_count = fields.Integer(string="资产数量", compute="_compute_asset_count")
    active = fields.Boolean(string="启用", default=True)
    note = fields.Text(string="说明")

    @api.depends("asset_ids")
    def _compute_asset_count(self):
        data = self.env["account.asset"]._read_group(
            [("category_id", "in", self.ids)], ["category_id"], ["__count"])
        mapped = {category.id: count for category, count in data}
        for rec in self:
            rec.asset_count = mapped.get(rec.id, 0)
