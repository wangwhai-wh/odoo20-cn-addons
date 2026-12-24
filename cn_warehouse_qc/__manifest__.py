# -*- coding: utf-8 -*-
{
    "name": "仓储盘点与不良品管理 (cn_warehouse_qc)",
    "version": "20.0.1.0.0",
    "category": "Inventory/Inventory",
    "author": "Custom (cn_warehouse_qc)",
    "summary": "月度/季度/半年盘点计划 + 人工复核校验 + 不良品仓转库 + 不合格品退回供应商 + 报废审批与追踪",
    "description": """
仓储盘点与不良品管理
====================

在 `cn_warehouse` 三仓布局之上补齐四件事：

* 盘点：月度 / 季度 / 半年 / 临时四类盘点计划，一键按库位生成账面明细；
  **盘点人与复核人分离**，差异行必须写差异原因，复核数与盘点数不一致直接退回重盘，
  复核通过才落库存调整（走 `stock.quant` 盘点口径，留盘点日期）。
  另配每日 cron，按频率自动开当期盘点单（草稿，等人开单）。
* 残次品：新增「不良品仓（NC）」，下设 `待判定` / `退货待发` / `报废待批` 三个库位；
  「不良品转库」向导把任意库位的料转到不良品仓并登记不良原因。
* 不合格品退回供应商：「退供应商」向导按批次/数量生成退货单（退货待发 → Vendors），
  带不良原因与原收货单号，可勾选直接确认出库。
* 报废追踪：报废走 Odoo 20 原生 `stock.move(is_scrap)`，扩展原因分类、审批人、审批时间、
  报废成本；**未审批不得完工**，另配报废明细、原因分布、按月趋势三个报表视图。

外部标识：`cn_warehouse_qc.loc_nc_stock`（待判定）、`loc_nc_return`（退货待发）、
`loc_nc_scrap`（报废待批）、`pt_nc_return`（不良品仓：退供应商）。
    """,
    "depends": ["base", "stock", "cn_warehouse"],
    "data": [
        "security/ir.access.csv",
        "data/cn_count_data.xml",
        "views/cn_count_views.xml",
        "views/cn_quality_views.xml",
        "views/cn_scrap_views.xml",
        "views/cn_menus.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
