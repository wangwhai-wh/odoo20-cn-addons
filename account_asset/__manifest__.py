{
    "name": "固定资产管理（account_asset 社区平替）",
    "version": "20.0.1.0.0",
    "category": "Accounting/Accounting",
    "author": "Custom (community replacement)",
    "summary": "固定资产卡片、折旧计划、月度折旧凭证；开源平替 Odoo 企业版 account_asset",
    "description": """
固定资产管理（account_asset 社区平替）
=====================================

Odoo 企业版 `account_asset` 的开源替代实现，模块名同为 `account_asset`，
因此依赖企业版该模块的第三方模块（例如 `filing_management_asset` 备案-资产关联）可以直接安装。

功能
----
* 固定资产卡片：编号、名称、类别、入账日期、原值、残值、保管人、存放地点；
* 资产类别：预设折旧方法（直线法 / 双倍余额递减法）、折旧期数、计提频率、三个默认科目与日记账；
* 折旧计划：按类别或手工生成折旧明细行（每期一行，含累计折旧与折余价值）；
* 折旧计提：单行计提或「一键计提到期行」，自动生成借贷平衡的记账凭证
  （借：折旧费用 / 贷：累计折旧），凭证上回链资产；
* 资产状态：草稿 → 折旧中 → 暂停 / 已折旧完，支持重置为草稿；
* 定时任务：每天自动计提所有已到期未计提的折旧行；
* 资产卡片提供折旧明细、折旧凭证两个页签，全程跟踪。

会计科目
--------
安装时自动补齐两个科目（若已存在则跳过）：`151100 累计折旧`、`660200 折旧费用`；
默认类别「机器设备」使用 `151000 固定资产`。

许可证：LGPL-3。
    """,
    "depends": ["account", "mail"],
    "data": [
        "security/ir.access.csv",
        "data/ir_cron_data.xml",
        "views/account_asset_views.xml",
        "views/account_asset_category_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": True,
    "license": "LGPL-3",
}
