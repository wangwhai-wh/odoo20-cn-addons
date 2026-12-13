{
    "name": "支付宝/微信收款 (cn_payment_collection)",
    "version": "20.0.1.5.0",
    "author": "Custom (cn_payment_collection)",
    "category": "Accounting/Localizations",
    "summary": "扫码收款、在线支付回调、收款单自动记账、支付宝/微信账单自动对账",
    "description": """
支付宝 / 微信收款模块
====================

两种收款方式，同一套收款单与记账逻辑：

1) 静态收款码（默认）：上传门店收款码 → 扫码台展示 → 收银员确认；
2) 在线支付：支付宝当面付（alipay.trade.precreate）、微信支付 Native 下单，
   平台异步通知验签（支付宝 RSA2 / 微信 APIv3 SHA256-RSA2048 + AES-256-GCM 解密）
   后按 out_trade_no 找到草稿收款单，核对金额并自动确认、自动记账，幂等可重入。

* 收款渠道：支付宝、微信支付、现金、银行转账；渠道可上传收款码、绑定日记账与科目、费率、在线支付密钥；
* 支付参数配置：管理员下载 JSON 模板填密钥/回调地址后上传导入，自动写入对应渠道并检查参数是否齐全；
* 扫码收款台：静态码展示 +「确认收款」；在线模式输入金额即自动下单出码（零点击），
  改金额自动作废旧草稿单重下，另有「刷新支付状态」；
* 收款单：客户、渠道、金额、交易流水号、关联发票；确认后自动生成记账分录
  （借 收款科目 / 借 手续费 / 贷 应收账款或预收账款），关联发票时核销应收行，发票自动变"已付款"；
* 收款退款：红字反向分录，留痕原收款单；
* 对账单：导入支付宝（GBK CSV）/ 微信支付（UTF-8 CSV）账单，按交易号、金额+日期自动匹配；
* 收款统计：按渠道、日期、经办人汇总。

回调地址（需外网可访问，配置在渠道的「回调地址前缀」）：
* /payment/cn/alipay/notify/<渠道ID>
* /payment/cn/wechat/notify/<渠道ID>
    """,
    "depends": ["base", "account", "mail"],
    "external_dependencies": {"python": ["cryptography"]},
    "data": [
        "security/cn_payment_security.xml",
        "security/ir.access.csv",
        "data/cn_payment_data.xml",
        "views/cn_channel_views.xml",
        "views/cn_receipt_views.xml",
        "views/cn_statement_views.xml",
        "views/cn_scan_views.xml",
        "views/cn_config_views.xml",
        "views/cn_menus.xml",
    ],
    "installable": True,
    "application": False,
    "post_init_hook": "post_init_hook",
    "license": "LGPL-3",
}



