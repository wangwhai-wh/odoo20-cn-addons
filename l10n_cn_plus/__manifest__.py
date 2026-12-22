{
    "name": "中国会计增强 (l10n_cn_plus)",
    "version": "20.0.1.0.2",
    "author": "Custom (l10n_cn_plus)",
    "category": "Accounting/Localizations",
    "summary": "记账凭证、中文账簿、资产负债表/利润表、期末结转，贴合中国财务习惯",
    "description": """
中国会计增强模块
================
在 Odoo 官方 l10n_cn 基础上补充中国财务实务习惯：

* 记账凭证：凭证字（记/收/付/转）、凭证号按期连续、附件张数、制单/审核/记账三签;
* 中文记账凭证打印（含金额大写、签字栏）;
* 账簿：总账、明细账、科目余额表、现金/银行日记账;
* 报表：资产负债表（期末/年初）、利润表（本期/本年累计）;
* 期末处理：结转本期损益到本年利润、年结转到利润分配—未分配利润;
* 一键载入中国科目表（小企业会计准则 / 企业会计准则）。
    """,
    "depends": ["account", "l10n_cn"],
    "data": [
        "security/cn_security.xml",
        "security/ir.access.csv",
        "views/account_move_views.xml",
        "views/cn_wizard_views.xml",
        "views/cn_menus.xml",
        "report/cn_voucher_report.xml",
        "report/cn_ledger_report.xml",
        "report/cn_statement_report.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
