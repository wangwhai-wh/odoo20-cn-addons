from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AccountAssetLine(models.Model):
    _name = "account.asset.line"
    _description = "资产折旧明细"
    _order = "asset_id, sequence, date"

    asset_id = fields.Many2one("account.asset", string="固定资产", required=True,
                               ondelete="cascade", index=True)
    sequence = fields.Integer(string="序号", default=10)
    date = fields.Date(string="计提日期", required=True, index=True)
    amount = fields.Monetary(string="本期折旧", currency_field="currency_id")
    accumulated_amount = fields.Monetary(string="累计折旧", currency_field="currency_id")
    residual_amount = fields.Monetary(string="折余价值", currency_field="currency_id")
    currency_id = fields.Many2one("res.currency", string="币种",
                                  related="asset_id.currency_id", store=True, readonly=True)
    company_id = fields.Many2one("res.company", string="公司",
                                 related="asset_id.company_id", store=True, readonly=True)
    move_id = fields.Many2one("account.move", string="折旧凭证", readonly=True, copy=False)
    state = fields.Selection(
        [("draft", "待计提"), ("review", "凭证待审核"), ("posted", "已计提")],
        string="状态", default="draft", required=True, copy=False, index=True)
    note = fields.Char(string="说明")

    # ------------------------------------------------------------------
    # 计提
    # ------------------------------------------------------------------
    def _prepare_move_values(self):
        self.ensure_one()
        asset = self.asset_id
        if not asset.account_depreciation_id or not asset.account_depreciation_expense_id:
            raise UserError("资产「%s」缺少累计折旧科目或折旧费用科目，无法计提。" % asset.name)
        journal = asset.journal_id or self.env["account.journal"].search([
            ("type", "=", "general"),
            ("company_id", "=", asset.company_id.id),
        ], limit=1)
        if not journal:
            raise UserError("没有可用的杂项日记账，无法生成折旧凭证。")
        label = "%s 折旧 %s" % (asset.code or asset.name, self.date)
        return {
            "move_type": "entry",
            "journal_id": journal.id,
            "date": self.date,
            "ref": label,
            "asset_id": asset.id,
            "asset_line_id": self.id,
            "line_ids": [
                (0, 0, {
                    "name": label,
                    "account_id": asset.account_depreciation_expense_id.id,
                    "debit": self.amount,
                    "credit": 0.0,
                }),
                (0, 0, {
                    "name": label,
                    "account_id": asset.account_depreciation_id.id,
                    "debit": 0.0,
                    "credit": self.amount,
                }),
            ],
        }

    def _voucher_needs_review(self, move):
        """本库启用了「中国凭证审核」（l10n_cn_plus）时，凭证必须经他人审核才能记账。"""
        self.ensure_one()
        if "cn_reviewed_by" not in move._fields:
            return False
        company = self.asset_id.company_id
        if not getattr(company, "cn_require_voucher_review", False):
            return False
        return not move.cn_reviewed_by

    def _check_asset_close(self):
        for asset in self.mapped("asset_id"):
            lines = asset.depreciation_line_ids
            if lines and all(l.state == "posted" for l in lines):
                asset.state = "close"

    def action_post(self):
        for line in self:
            if line.state == "posted":
                continue
            if line.amount <= 0:
                raise UserError("折旧金额必须大于 0。")
            move = line.move_id
            if not move:
                move = self.env["account.move"].create(line._prepare_move_values())
                line.write({"move_id": move.id})
            if line._voucher_needs_review(move):
                # 已生成凭证，等待审核人审核后再记账
                line.write({"state": "review"})
                continue
            if move.state == "draft":
                move.action_post()
            line.write({"state": "posted"})
            asset = line.asset_id
            asset.message_post(body=_("已计提 %(date)s 折旧 %(amount)s。") % {
                "date": line.date, "amount": line.amount,
            })
        self._check_asset_close()
        return True

    def action_sync_state(self):
        """把已审核并记账的折旧凭证同步为「已计提」。"""
        for line in self.filtered(lambda l: l.state == "review" and l.move_id):
            if line.move_id.state == "posted":
                line.write({"state": "posted"})
        self._check_asset_close()
        return True

    def action_open_move(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "折旧凭证",
            "res_model": "account.move",
            "res_id": self.move_id.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_reset_draft(self):
        for line in self:
            if line.move_id:
                if line.move_id.state == "posted":
                    line.move_id.button_draft()
                line.move_id.unlink()
            line.write({"move_id": False, "state": "draft"})
        return True

    # ------------------------------------------------------------------
    # 定时任务入口
    # ------------------------------------------------------------------
    @api.model
    def _cron_post_due_depreciation(self):
        today = fields.Date.context_today(self)
        # 先同步已被审核记账的凭证，再计提到期行
        self.search([("state", "=", "review")]).action_sync_state()
        lines = self.search([("state", "=", "draft"), ("date", "<=", today)])
        if lines:
            lines.action_post()
        return True
