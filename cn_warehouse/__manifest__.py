# -*- coding: utf-8 -*-
{
    "name": "仓库布局：来料 / 半成品 / 成品三仓 (cn_warehouse)",
    "version": "20.0.1.0.0",
    "category": "Inventory/Inventory",
    "author": "Custom (cn_warehouse)",
    "summary": "来料仓、半成品仓、成品仓分立，来料两步收货（收货待检 → 来料入库），各仓独立存放库位",
    "description": """
仓库布局：来料 / 半成品 / 成品三仓
===================================

把「一个 WH 全装下」的默认布局拆成三个自有仓库，各自带独立存放库位与作业类型：

* 来料仓（RM）：**两步收货**——供应商 → `来料仓/收货待检` → `来料仓/来料入库`；
  来料检合格才转入来料入库，账上分得清「在检」与「可用」；
* 半成品仓（SFG）：一步收货，存放库位 `半成品仓/半成品存放`；
  工序间流转的半成品单独建账，不再混在原材料里；
* 成品仓（FG）：一步收货，存放库位 `成品仓/成品存放`，
  发货作业从成品存放出库，成品不再与在制品同库。

三个仓库都保留 Odoo 原生的收货 / 内部调拨 / 发货 / 生产入库四类作业类型，
作业类型名称统一加仓库前缀，扫码枪与作业看板上不会串仓。

与 MES 的衔接（配合 mes_pipeline 20.0.3.1.0）：

* 完工入库落 `成品仓/成品存放`；
* 按 BOM 倒扣原材料时从 `来料仓/来料入库` 扣料，半成品过站留在 `半成品仓/半成品存放`。

库位通过外部标识固定，便于二开直接引用：

* `cn_warehouse.loc_rm_stock`（来料入库）、`cn_warehouse.loc_rm_input`（收货待检）
* `cn_warehouse.loc_sfg_stock`（半成品存放）
* `cn_warehouse.loc_fg_stock`（成品存放）
    """,
    "depends": ["base", "stock", "mrp"],
    "data": [],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
