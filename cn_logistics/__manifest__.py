# -*- coding: utf-8 -*-
{
    'name': '物流管理：线边配送与发货留痕 (cn_logistics)',
    'version': '20.0.1.0.1',
    'category': 'Inventory/Inventory',
    'summary': '按生产计划把物料配送到工位线边库位，成品发货关联销售单据并全程留痕',
    'description': """
物流管理（cn_logistics）
==============================
* 工位（mes.workstation）自动挂「线边仓/工位」库位，作为配送落点
* 物料配送单：按生产计划（mes.order）BOM 展开需求 → 从仓库配送到工位，配送人/岗位签收全程留痕
* 成品发货登记：关联销售订单与发货出库单，登记物流公司、车牌、司机、单号、签收结果
* 配送执行明细、发货留痕分析两张报表
    """,
    'author': 'wangwhai',
    'website': 'https://github.com/wangwhai-wh/odoo20-cn-addons',
    'license': 'LGPL-3',
    'depends': ['base', 'stock', 'mrp', 'sale_stock', 'cn_warehouse', 'mes_pipeline'],
    'data': [
        'security/ir.access.csv',
        'data/cn_logistics_data.xml',
        'views/cn_line_supply_views.xml',
        'views/cn_shipment_views.xml',
        'views/mes_workstation_views.xml',
        'views/cn_logistics_menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}


