"""安装后初始化：补齐折旧相关科目、默认资产类别与三张示例资产。"""

import logging

from dateutil.relativedelta import relativedelta

from odoo import fields

_logger = logging.getLogger(__name__)


def _ensure_account(env, code, name, account_type):
    Account = env["account.account"]
    company = env.company
    account = Account.search([
        ("name", "=", name),
        ("account_type", "=", account_type),
        ("company_ids", "in", company.id),
    ], limit=1)
    if account:
        return account
    try:
        account = Account.create({
            "name": name,
            "code": code,
            "account_type": account_type,
            "company_ids": [(6, 0, [company.id])],
        })
        _logger.info("account_asset: 创建科目 %s %s", code, name)
    except Exception as exc:  # noqa: BLE001
        _logger.warning("account_asset: 创建科目 %s 失败：%s", code, exc)
        return Account.search([("account_type", "=", account_type)], limit=1)
    return account


def post_init_hook(env):
    company = env.company
    depreciation_account = _ensure_account(env, "151100", "累计折旧", "asset_fixed")
    expense_account = _ensure_account(env, "660200", "折旧费用", "expense")
    fixed_asset_account = env["account.account"].search([
        ("account_type", "=", "asset_fixed"),
        ("name", "=", "Fixed Assets"),
    ], limit=1) or env["account.account"].search([("account_type", "=", "asset_fixed")], limit=1)
    journal = env["account.journal"].search([
        ("type", "=", "general"),
        ("company_id", "=", company.id),
    ], limit=1)

    Category = env["account.asset.category"]
    category = Category.search([("company_id", "=", company.id)], limit=1)
    if not category:
        category = Category.create({
            "name": "机器设备",
            "code": "MACH",
            "company_id": company.id,
            "method": "linear",
            "method_number": 60,
            "method_period": "1",
            "account_asset_id": fixed_asset_account.id if fixed_asset_account else False,
            "account_depreciation_id": depreciation_account.id if depreciation_account else False,
            "account_depreciation_expense_id": expense_account.id if expense_account else False,
            "journal_id": journal.id if journal else False,
        })

    Asset = env["account.asset"]
    if Asset.search_count([("company_id", "=", company.id)]):
        return

    today = fields.Date.context_today(Asset)
    samples = [
        ("FA-001", "315T 冲压机", 1_260_000.0, 60_000.0, 120, today - relativedelta(months=8)),
        ("FA-002", "机器人焊接工作站", 860_000.0, 40_000.0, 120, today - relativedelta(months=30)),
        ("FA-003", "3 吨叉车", 168_000.0, 8_000.0, 60, today - relativedelta(months=15)),
    ]
    for code, name, value, salvage, periods, date in samples:
        asset = Asset.create({
            "name": name,
            "code": code,
            "category_id": category.id,
            "company_id": company.id,
            "date": date,
            "original_value": value,
            "salvage_value": salvage,
            "method": "linear",
            "method_number": periods,
            "method_period": "1",
            "account_asset_id": category.account_asset_id.id,
            "account_depreciation_id": category.account_depreciation_id.id,
            "account_depreciation_expense_id": category.account_depreciation_expense_id.id,
            "journal_id": category.journal_id.id,
        })
        asset.action_confirm()
    _logger.info("account_asset: 已创建 %s 张示例固定资产", len(samples))
