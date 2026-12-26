# -*- coding: utf-8 -*-
{
    "name": "业务单据-凭证核对闭环 (cn_account_reconcile)",
    "version": "20.0.1.1.0",
    "author": "Custom (cn_account_reconcile)",
    "category": "Accounting/Localizations",
    "summary": "出入库/收款等业务单据与会计凭证成套核对：单据金额、凭证号、凭证金额与差异穿透核对",
    "description": """
业务单据-凭证核对闭环（cn_account_reconcile）
============================================

在 Odoo 原生库存计价凭证（stock_account）与自研收款单、固定资产折旧凭证之上，
补一张「业务单据 ↔ 会计凭证」成套核对表，解决业务单据与凭证对不上、找不到凭证的问题：

* 库存出入库单：按 stock.move 汇总收发存金额，反查挂在 move 上的会计凭证；
* 收款单（cn.payment.receipt）：单据金额与已生成记账凭证核对；
* 核对状态：已出凭证且金额一致 / 有凭证金额不符 / 未出凭证 / 草稿凭证；
* 差异汇总：单据数、已出凭证数、未出凭证数、金额不符数、收发存合计、凭证合计、差异合计；
* 支持按公司、期间、单据类型过滤，凭证号可穿透跳转。

口径说明
--------
* 库存单据金额取 stock.move 估价（value，缺省时按 数量 × 单价）；
* 凭证金额取关联凭证借方合计；金额容差 0.01 元视为一致；
* 草稿凭证单独标注，不计入「已记账」核对口径；
* 固定资产折旧凭证、委外/生产成本凭证在后续成本模块落地后纳入同一视图。
    """,
    "depends": ["account", "stock", "stock_account"],
    "data": [
        "security/ir.access.csv",
        "views/cn_reconcile_views.xml",
        "report/cn_reconcile_report.xml",
    ],
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
