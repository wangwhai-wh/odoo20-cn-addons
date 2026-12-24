{
    "name": "流水线 MES 管理 (mes_pipeline)",
    "version": "20.0.3.1.0",
    "category": "Manufacturing/Manufacturing",
    "author": "Custom (mes_pipeline)",
    "summary": "人机料法环信测七要素全打通：物料批次追溯 + 上岗资质拦截 + 工艺版本快照与首件确认 + 环境挂工单 + 超期量具硬拦截 + 设备保养维修 MTBF/MTTR",
    "description": """
流水线 MES 管理
===============

按「人、机、料、法、环、信、测」七要素组织，20.0.3.0.0 补齐七要素之间的断点：

* 人：人员资质/上岗证（可操作工序、有效期、证件扫描件、培训与考评人）；
  **扫码按资质硬拦截**：证过期或未授权该工序，扫码台直接拦下；
* 料：**物料台账 + 批次台账**（批次号、供应商、来料检四态、效期推算、库位）；
  工单绑定成品批次与投入批次，过站与扫码记录都带批次，**可按批次正反向追溯**；
* 法：27 道工序、工艺指南 PDF 与阅读确认；**开工自动快照工艺版本**（改 SOP 不影响历史举证）；
  **首件确认**（判定、实测值、照片、用量具），要求首件的工序未判定合格不准过站；
* 环：温湿度/洁净度/照度/噪声记录，**可关联工单与批次**，超限自动标红并可登记处置；
* 信：扫码台、生产订单、扫描记录全量留痕，记录带人、岗位、工序、批次、时间五要素；
* 测：量检具台账 + **校准记录**，校准有效/即将到期/超期/停用四态；
  **超期量具在首件确认时硬拦截**，不只是标红；
* 机：设备台账由**设备部**归口，按设备类型预置点检项目，每日 06:00 自动建点检单；
  三色状态（绿=正常 / 黄=异常不影响生产 / 红=故障停机），故障不因点检合格自动转绿；
  **新增保养计划与维修工单**，自动统计故障次数、累计停机、MTTR、MTBF。
    """,
    "depends": ["base", "product", "mail", "stock", "mrp", "cn_warehouse"],
    "data": [
        "data/mes_data.xml",
        "data/mes_scanner_data.xml",
        "security/mes_security.xml",
        "security/ir.access.csv",
        "data/mes_equipment_data.xml",
        "views/mes_process_views.xml",
        "views/mes_guide_views.xml",
        "views/mes_order_views.xml",
        "views/mes_scan_views.xml",
        "views/mes_scanner_views.xml",
        "views/mes_basic_views.xml",
        "views/mes_equipment_views.xml",
        "views/mes_environment_views.xml",
        "views/mes_gauge_views.xml",
        "views/mes_operator_views.xml",
        "views/mes_extra_views.xml",
        "views/mes_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "mes_pipeline/static/src/scss/mes_scanner.scss",
            "mes_pipeline/static/src/xml/mes_scanner_field.xml",
            "mes_pipeline/static/src/js/mes_scanner_field.js",
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
