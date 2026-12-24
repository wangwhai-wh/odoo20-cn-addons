# -*- coding: utf-8 -*-
{
    'name': '网站 SEO / AEO / GEO 优化 (cn_website_seo)',
    'version': '20.0.1.0.0',
    'category': 'Website/Website',
    'summary': '关键词库与曝光率、页面体检评分、JSON-LD 结构化数据、robots/llms.txt 与爬虫抓取留痕',
    'description': """
网站 SEO / AEO / GEO 优化（cn_website_seo）
==========================================

面向中国中小企业官网的三件事：

1. 关键词曝光率
   * 关键词库 cn.seo.keyword：按品牌词 / 品类词 / 长尾词 / 问答词 / 地域词分类，可指定目标页面；
   * 自动统计每个关键词覆盖多少页面、多少页面标题命中，给出覆盖率；
   * 页面侧写主关键词、H1，体检时校验关键词是否进标题、描述、正文。

2. 页面体检与结构化数据（AEO / GEO）
   * 每页 0-100 分体检：标题长度、描述长度、关键词命中、H1、可索引、JSON-LD、图片 alt、正文体量、Sitemap 优先级、内链；
   * 全站体检批次 cn.seo.audit，逐页留问题清单，可排序看最差页面；
   * 自动在 head 输出 schema.org JSON-LD（Organization / WebSite / BreadcrumbList / WebPage / Article / FAQPage）。

3. 提升爬虫抓取成功率
   * robots.txt 增加 AI 爬虫策略段（允许检索型、屏蔽训练型），保留原有自定义规则；
   * 一键按已发布页面生成 llms.txt（给生成式引擎读的站点说明）；
   * Sitemap 支持按页设置 priority / changefreq；
   * 爬虫抓取日志 cn.seo.crawl.log：记录哪个机器人、抓了哪条路径、状态码、耗时，按机器人汇总抓取成功率，4xx 页面直接暴露给运营。

许可 LGPL-3，与 Odoo 社区生态一致。
    """,
    'author': 'wangwhai',
    'website': 'https://github.com/wangwhai-wh/odoo20-cn-addons',
    'license': 'LGPL-3',
    'depends': ['website'],
    'data': [
        'security/ir.access.csv',
        'views/website_page_views.xml',
        'views/seo_keyword_views.xml',
        'views/seo_audit_views.xml',
        'views/seo_crawl_log_views.xml',
        'views/res_config_settings_views.xml',
        'views/seo_menus.xml',
        'views/seo_templates.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
