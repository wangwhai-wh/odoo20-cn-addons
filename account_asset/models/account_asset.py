from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class AccountAsset(models.Model):
    _name = "account.asset"
    _description = "固定资产"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"

    name = fields.Char(string="资产名称", required=True, tracking=True)
    code = fields.Char(string="资产编号", copy=False, tracking=True, index=True)
    category_id = fields.Many2one("account.asset.category", string="资产类别", tracking=True)
    company_id = fields.Many2one(
        "res.company", string="公司", required=True, index=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        "res.currency", string="币种", related="company_id.currency_id",
        store=True, readonly=True)
    partner_id = fields.Many2one("res.partner", string="供应商")
    custodian_id = fields.Many2one("res.users", string="保管人", tracking=True)
    location = fields.Char(string="存放地点")
    serial_number = fields.Char(string="出厂编号 / 序列号")

    date = fields.Date(string="入账日期", required=True, tracking=True,
                       default=fields.Date.context_today)
    original_value = fields.Monetary(string="原值", currency_field="currency_id",
                                     required=True, tracking=True)
    salvage_value = fields.Monetary(string="残值", currency_field="currency_id")

    method = fields.Selection(
        [("linear", "直线法"), ("declining", "双倍余额递减法")],
        string="折旧方法", default="linear", required=True)
    method_number = fields.Integer(string="折旧期数", default=60, required=True)
    method_period = fields.Selection(
        [("1", "按月"), ("3", "按季"), ("12", "按年")],
        string="计提频率", default="1", required=True)
    depreciation_rate = fields.Float(string="每期折旧率(%)", compute="_compute_amounts")

    account_asset_id = fields.Many2one(
        "account.account", string="固定资产科目",
        domain="[('account_type', '=', 'asset_fixed')]")
    account_depreciation_id = fields.Many2one(
        "account.account", string="累计折旧科目",
        domain="[('account_type', 'in', ('asset_fixed', 'liability_non_current'))]")
    account_depreciation_expense_id = fields.Many2one(
        "account.account", string="折旧费用科目",
        domain="[('account_type', 'in', ('expense', 'expense_direct_cost'))]")
    journal_id = fields.Many2one("account.journal", string="折旧日记账",
                                 domain="[('type', '=', 'general')]")

    state = fields.Selection(
        [("draft", "草稿"), ("open", "折旧中"), ("paused", "暂停"), ("close", "已折旧完")],
        string="状态", default="draft", required=True, tracking=True, copy=False)

    depreciation_line_ids = fields.One2many(
        "account.asset.line", "asset_id", string="折旧明细", copy=False)
    move_ids = fields.One2many("account.move", "asset_id", string="折旧凭证", readonly=True)
    move_count = fields.Integer(string="凭证数", compute="_compute_amounts")

    value_depreciated = fields.Monetary(string="累计折旧", currency_field="currency_id",
                                        compute="_compute_amounts")
    value_residual = fields.Monetary(string="折余价值", currency_field="currency_id",
                                     compute="_compute_amounts")
    posted_lines_count = fields.Integer(string="已计提期数", compute="_compute_amounts")

    note = fields.Text(string="备注")
    active = fields.Boolean(string="启用", default=True)

    _code_company_uniq = models.Constraint(
        "unique(code, company_id)", "同一公司内资产编号不能重复！")

    # ------------------------------------------------------------------
    # 计算
    # ------------------------------------------------------------------
    @api.depends("original_value", "salvage_value", "method_number", "depreciation_line_ids.amount",
                 "depreciation_line_ids.state", "move_ids")
    def _compute_amounts(self):
        for rec in self:
            posted = rec.depreciation_line_ids.filtered(lambda l: l.state == "posted")
            rec.value_depreciated = sum(posted.mapped("amount"))
            rec.value_residual = rec.original_value - rec.value_depreciated
            rec.move_count = len(rec.move_ids)
            rec.posted_lines_count = len(posted)
            periods = rec.method_number or 1
            depreciable = (rec.original_value or 0.0) - (rec.salvage_value or 0.0)
            if rec.method == "declining":
                rec.depreciation_rate = round(200.0 / periods, 4)
            else:
                rec.depreciation_rate = round(depreciable / periods / (rec.original_value or 1.0) * 100, 4)

    # ------------------------------------------------------------------
    # onchange：选类别带出默认值
    # ------------------------------------------------------------------
    _CATEGORY_DEFAULTS = (
        "method", "method_number", "method_period", "account_asset_id",
        "account_depreciation_id", "account_depreciation_expense_id", "journal_id",
    )

    def _apply_category_defaults(self, vals):
        """接口/导入创建时 onchange 不会执行，这里补齐类别默认值。"""
        category = self.env["account.asset.category"].browse(vals.get("category_id") or [])
        if not category:
            return vals
        for fname in self._CATEGORY_DEFAULTS:
            if not vals.get(fname) and category[fname]:
                value = category[fname]
                vals[fname] = value.id if category._fields[fname].type == "many2one" else value
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._apply_category_defaults(dict(v)) for v in vals_list])

    @api.onchange("category_id")
    def _onchange_category_id(self):
        category = self.category_id
        if not category:
            return
        self.method = category.method
        self.method_number = category.method_number
        self.method_period = category.method_period
        self.account_asset_id = category.account_asset_id
        self.account_depreciation_id = category.account_depreciation_id
        self.account_depreciation_expense_id = category.account_depreciation_expense_id
        self.journal_id = category.journal_id

    # ------------------------------------------------------------------
    # 折旧计划
    # ------------------------------------------------------------------
    def _get_period_months(self):
        self.ensure_one()
        return int(self.method_period or "1")

    def _get_depreciation_board(self):
        """返回 [{'date': date, 'amount': float}, ...] 形式的折旧计划。"""
        self.ensure_one()
        periods = max(self.method_number or 0, 1)
        months = self._get_period_months()
        depreciable = round((self.original_value or 0.0) - (self.salvage_value or 0.0), 2)
        if depreciable <= 0:
            raise UserError("原值必须大于残值，否则没有可折旧金额。")
        board = []
        remaining = depreciable
        start = self.date
        for index in range(1, periods + 1):
            line_date = start + relativedelta(months=months * index)
            line_date = line_date + relativedelta(day=31)  # 取期末
            if index == periods:
                amount = round(remaining, 2)
            elif self.method == "declining":
                rate = 2.0 / periods
                amount = round(remaining * rate, 2)
                if amount > remaining:
                    amount = round(remaining, 2)
            else:
                amount = round(depreciable / periods, 2)
                if amount > remaining:
                    amount = round(remaining, 2)
            remaining = round(remaining - amount, 2)
            board.append({"date": line_date, "amount": amount})
            if remaining <= 0:
                break
        return board

    def _generate_depreciation_lines(self):
        Line = self.env["account.asset.line"]
        for rec in self:
            posted = rec.depreciation_line_ids.filtered(lambda l: l.state == "posted")
            if posted:
                raise UserError(
                    "「%s」已有 %s 期折旧已计提，不能再重新生成折旧计划。"
                    "如需重排，请先删除相关折旧凭证。" % (rec.name, len(posted)))
            rec.depreciation_line_ids.unlink()
            board = rec._get_depreciation_board()
            accumulated = 0.0
            commands = []
            for index, item in enumerate(board, start=1):
                accumulated = round(accumulated + item["amount"], 2)
                commands.append((0, 0, {
                    "sequence": index * 10,
                    "date": item["date"],
                    "amount": item["amount"],
                    "accumulated_amount": accumulated,
                    "residual_amount": round(rec.original_value - accumulated, 2),
                }))
            if commands:
                rec.write({"depreciation_line_ids": commands})
        return True

    # ------------------------------------------------------------------
    # 按钮动作
    # ------------------------------------------------------------------
    def action_confirm(self):
        for rec in self:
            if not rec.depreciation_line_ids:
                rec._generate_depreciation_lines()
            rec.state = "open"
        return True

    def action_compute_depreciation(self):
        self._generate_depreciation_lines()
        return True

    def action_pause(self):
        self.write({"state": "paused"})
        return True

    def action_resume(self):
        self.write({"state": "open"})
        return True

    def action_close(self):
        self.write({"state": "close"})
        return True

    def action_set_draft(self):
        if self.env["account.asset.line"].search_count([
                ("asset_id", "in", self.ids), ("state", "=", "posted")]):
            raise UserError("已有折旧凭证的资产不能重置为草稿，请先删除折旧凭证。")
        self.depreciation_line_ids.unlink()
        self.write({"state": "draft"})
        return True

    def action_post_due_depreciation(self):
        """计提所有日期已到且未计提的折旧行。"""
        self.mapped("depreciation_line_ids").filtered(
            lambda l: l.state == "review").action_sync_state()
        lines = self.depreciation_line_ids.filtered(
            lambda l: l.state == "draft" and l.date <= fields.Date.context_today(self))
        if not lines:
            raise UserError("没有到期未计提的折旧行。")
        lines.action_post()
        review = lines.filtered(lambda l: l.state == "review")
        if review:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": "折旧凭证已生成",
                    "message": "共 %s 期，其中 %s 张凭证等待审核（会计 → 凭证 → 审核）后自动转为已计提。"
                               % (len(lines), len(review)),
                    "type": "warning",
                    "sticky": True,
                    "next": {"type": "ir.actions.act_window_close"},
                },
            }
        return True

    def action_sync_vouchers(self):
        """把已审核记账的折旧凭证同步回折旧明细。"""
        self.depreciation_line_ids.action_sync_state()
        return True

    def action_view_moves(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "折旧凭证",
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("asset_id", "=", self.id)],
            "context": {"create": False},
        }
