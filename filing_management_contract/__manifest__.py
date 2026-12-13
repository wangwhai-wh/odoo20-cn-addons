{
    'name': '备案管理-合同关联',
    'summary': '把备案台账挂到销售订单与采购订单上',
    'category': 'Productivity/Documents',
    'version': '20.0.1.0.0',
    'license': 'LGPL-3',
    'author': 'Custom',
    'depends': ['filing_management', 'sale', 'purchase'],
    'data': [
        'views/filing_contract_views.xml',
    ],
    'installable': True,
    'application': False,
}
