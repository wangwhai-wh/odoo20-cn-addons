{
    "name": "中国增值税申报（社区版）",
    "version": "20.0.1.1.0",
    "author": "Custom (cn_vat_report)",
    "category": "Accounting/Localizations",
    "summary": "一般纳税人/小规模增值税申报表：主表 + 附表一（销售）+ 附表二（进项），纯 account 依赖，不需要企业版 account_reports",
    "description": """
中国增值税申报（社区版）
========================
企业版 `account_reports` 才有的增值税申报能力，本模块用社区版 `account` 实现：

* 主表：按适用税率计税销售额、简易办法计税销售额、免税销售额、销项税额、
  进项税额、上期留抵、进项税额转出、应抵扣税额合计、实际抵扣税额、应纳税额、
  期末留抵、简易计税应纳税额、应纳税额合计、期末未缴税额；
* 附表一（本期销售情况明细）：按 13% / 9% / 6% / 5% / 3% / 免税 分行列示销售额与销项税额；
* 附表二（本期进项税额明细）：按税率分行列示进项税额；
* 取数：已记账凭证的税额行（`tax_line_id`）+ 带税科目行，按 `account.tax` 的
  `amount` 与 `type_tax_use` 自动分档；可用「增值税税种归类」把任意税种手工指到指定行；
* 行项目可在「增值税申报行定义」界面维护（栏次、名称、顺序、合计公式、加粗），
  合计行用表达式（如 `INPUT_TAX+PRIOR_CREDIT-INPUT_TRANSFER-REFUND`）计算；
* 表尾校验行：附表一销项税额合计、附表二进项税额合计与主表对应行的差异，便于自检；
* 支持纳税人类型（一般 / 小规模）、上期留抵税额、手工进项税额转出、
  期初未缴税额与本期已缴税额（主表 25 / 27 / 28 行）；
* 小规模纳税人按征收率口径：1% / 3% / 5% 全部进「简易计税应纳税额」，
  进项不得抵扣，附表二不取数。

不含：附加税费（城建税、教育费附加）申报、即征即退、出口退（免）税明细、
跨期留抵自动结转（可用上期留抵字段手工带入）。
    """,
    "depends": ["account"],
    "data": [
        "security/ir.access.csv",
        "data/cn_vat_line_data.xml",
        "views/cn_vat_views.xml",
        "report/cn_vat_report.xml",
    ],
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
