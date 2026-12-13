{
    'name': '备案管理',
    'summary': '备案台账、两级审批、有效期预警与备案登记表',
    'description': """
备案管理
========
通用备案台账模块，用一个可配置的“备案类型”主数据覆盖网站 ICP 备案、
项目投资备案、印章证照备案、资产设备备案等场景。

主要能力：
- 备案台账：编号自动生成
- 两级审批：提交初审 → 初审通过 → 终审通过 → 已备案，任一级可驳回
- 有效期管理与到期预警（每日巡检 + 负责人待办活动）
- 变更记录留痕、附件与沟通记录
- 多公司隔离、备案专员/主管两级权限
- PDF《备案登记表》打印

配套桥接模块：filing_management_contract / _project / _asset，
把台账挂到销售订单、采购订单、项目和企业资产上。
    """,
    'category': 'Productivity/Documents',
    'version': '20.0.1.0.0',
    'license': 'LGPL-3',
    'author': 'Custom',
    'depends': ['base', 'mail'],
    'data': [
        'security/filing_security.xml',
        'security/ir.access.csv',
        'data/filing_sequence.xml',
        'data/filing_category_data.xml',
        'data/filing_cron.xml',
        'views/filing_category_views.xml',
        'views/filing_record_views.xml',
        'views/filing_menus.xml',
        'report/filing_report.xml',
        'report/filing_report_templates.xml',
    ],
    'demo': [
        'demo/filing_demo.xml',
    ],
    'installable': True,
    'application': True,
}
