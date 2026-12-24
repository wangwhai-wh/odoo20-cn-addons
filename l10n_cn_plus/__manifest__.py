{
    "name": "中国会计增强 (l10n_cn_plus)",
    "version": "20.0.1.1.0",
    "author": "Custom (l10n_cn_plus)",
    "category": "Accounting/Localizations",
    "summary": "记账凭证、中文账簿、资产负债表/双口径利润表（含新列报准则五类·分析填列）、期末结转，贴合中国财务习惯",
    "description": """
中国会计增强模块
================
在 Odoo 官方 l10n_cn 基础上补充中国财务实务习惯：

* 记账凭证：凭证字（记/收/付/转）、凭证号按期连续、附件张数、制单/审核/记账三签;
* 中文记账凭证打印（含金额大写、签字栏）;
* 账簿：总账、明细账、科目余额表、现金/银行日记账;
* 报表：资产负债表（期末/年初）、利润表（现行口径 本期/本年累计）、
  利润表（新列报准则五类·分析填列）;
* 新列报准则：按《企业会计准则第30号——财务报表列报》（财会〔2026〕11号）
  把损益分经营/投资/筹资/所得税费用/终止经营五类，行项目逐行对齐财政部
  《一般企业利润表的列报格式和列报方法》：经营 10 行 → 经营利润 → 投资 9 行
  → 经营及投资利润 → 筹资 2 行 → 持续经营利润总额 → 净利润 → 其他综合收益
  两组明细 → 综合收益总额；凭证行级 + 科目级归类，行定义表驱动取数（分析填列），
  合计项按公式计算，页眉附编制口径、表尾附未归类校验行;
* 期末处理：结转本期损益到本年利润、年结转到利润分配—未分配利润;
* 一键载入中国科目表（小企业会计准则 / 企业会计准则）。
    """,
    "depends": ["account", "l10n_cn"],
    "data": [
        "security/cn_security.xml",
        "security/ir.access.csv",
        "data/cn_pl_line_data.xml",
        "views/cn_menus_tree.xml",
        "views/account_move_views.xml",
        "views/cn_pl_line_views.xml",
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
