{
    "name": "流水线 MES 管理 (mes_pipeline)",
    "version": "20.0.1.1.0",
    "category": "Manufacturing/Manufacturing",
    "author": "Custom (mes_pipeline)",
    "summary": "27 道工序扫码防错 + 工艺指南 PDF 按岗位上发与阅读确认",
    "description": """
流水线 MES 管理
===============

* 工序主数据：27 道工序（可自行改名/增删），每道工序绑定岗位；
* 岗位：每道工序对应一个岗位，岗位绑定操作人员；
* 工艺指南：技术部上传 PDF，按工序下发到对应岗位，操作工只能在扫码台看到本岗位/本工序的指南；
* 扫码防错：每道工序必须扫产品二维码（产品条码）才能过站，跳工序、重复扫描、非本岗位人员扫描都被系统拦住；
* 工艺确认：新工序首次扫描前必须勾选「已阅读工艺指南」，系统留痕（谁、何时、哪份指南）；
* 生产订单：下单后自动生成 27 道工序流转明细，实时显示当前工序与进度；
* 扫描记录：全部扫描（合格/不合格/被拦截）留痕，可按订单、工序、人员、时间检索。
* 扫码枪自动适配：焦点常驻、扫完即过站（回车/制表符或无回车按静默时间判定）、
  条码前缀后缀与 GS1 头自动清洗、连击去重、成功/拦截声光反馈、
  多工序岗位自动取该订单下一道待过工序；不同品牌扫码枪按人员分配配置。
    """,
    "depends": ["base", "product", "mail", "stock", "mrp"],
    "data": [
        "data/mes_data.xml",
        "data/mes_scanner_data.xml",
        "security/mes_security.xml",
        "security/ir.access.csv",
        "views/mes_process_views.xml",
        "views/mes_guide_views.xml",
        "views/mes_order_views.xml",
        "views/mes_scan_views.xml",
        "views/mes_scanner_views.xml",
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
