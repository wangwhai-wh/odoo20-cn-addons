# -*- coding: utf-8 -*-
{
    'name': '豆包AI管理',
    'version': '20.0.1.1.0',
    'category': 'Productivity/Automation',
    'summary': '销售/采购/库存自动对账 + 客户来信 AI 自动客服',
    'description': """
豆包AI管理
===========

一个把「财务-销售-仓库」三账对齐与「客户来信自动应答」放在一起的运营中台：

* 自动对账
    - 销售订单 ↔ 已开票 ↔ 已收款
    - 采购订单 ↔ 已收货 ↔ 供应商账单
    - 库存估值 ↔ 存货科目总账余额
    - 按规则生成差异明细，支持忽略/标记已处理，可定时每日自动执行

* 自动客服
    - 监听客户来信（mail.message 入站邮件），自动生成客服工单
    - FAQ 知识库 + 大模型生成答复，按置信度选择「直接发送」或「仅出草稿」
    - 人工可一键接管、改写、发送

* AI 能力
    接入火山方舟（豆包）OpenAI 兼容接口，填写 base_url / api_key / model 即可启用；
    未配置密钥时自动降级为 FAQ 关键字匹配 + 模板回复，不影响业务流转。

* 稳定性与可观测
    - 每次调用落库为「AI 调用日志」：用途、模型、耗时、HTTP 状态、重试次数、tokens、错误原文
    - 失败自动重试（网络错误 / 429 / 5xx），近 N 分钟失败达阈值自动熔断，避免拖慢工单
    - 提示词模板可维护，改口径不用改代码
    - 工单响应时限可配，超时未回复自动标红；可一键把工单沉淀进知识库
    """,
    'author': 'Custom',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'mail',
        'account',
        'sale',
        'purchase',
        'stock',
        'stock_account',
    ],
    'data': [
        'security/doubao_security.xml',
        'security/ir.access.csv',
        'data/doubao_sequence.xml',
        'data/doubao_reconcile_data.xml',
        'data/doubao_faq_data.xml',
        'data/doubao_prompt_data.xml',
        'data/doubao_cron.xml',
        'views/doubao_reconcile_views.xml',
        'views/doubao_cs_views.xml',
        'views/doubao_ai_views.xml',
        'views/doubao_config_views.xml',
        'views/doubao_menus.xml',
    ],
    'application': True,
    'installable': True,
}
