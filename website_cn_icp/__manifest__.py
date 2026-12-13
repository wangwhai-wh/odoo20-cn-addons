{
    "name": "Website CN ICP Footer",
    "summary": "网站页脚备案信息（ICP/公安备案）+ 网站管理菜单",
    "description": """
网站页脚备案信息
================

按中国大陆网站合规要求，在企业官网页脚展示 ICP 备案号与公安备案号，并在「网站 → 配置」下提供管理菜单。

* 备案号维护在网站记录上，一处填写全站生效；
* 可关联「备案管理」中的网站/域名 ICP 备案记录，自动取外部备案号，避免重复录入；
* 页脚渲染在版权行下方，链接默认指向工信部与公安部备案查询入口；
* 未填写时页脚不显示任何内容，不影响原有版面。
""",
    "version": "20.0.1.0.0",
    "category": "Website/Website",
    "license": "LGPL-3",
    "author": "cn_test",
    "depends": ["website", "filing_management"],
    "data": [
        "views/website_views.xml",
        "views/footer_templates.xml",
    ],
    "installable": True,
    "application": False,
}