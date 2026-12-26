# 变更记录

## v1.11.0 — 销售成本毛利预警 + 单据-凭证核对闭环 + 往来账簿（2026-12-26）

### 新模块 `sale_order_cost 20.0.1.0.0`（depends sale_management）

- **行成本测算**：行成本 = 数量 × 单位成本；单位成本默认取产品标准成本（`standard_price`），可手工覆盖。
- **订单成本汇总**：订单成本 = Σ行成本 + 附加费用；附加费用 = 订单不含税金额 × 附加费用率。
- **毛利分析**：毛利 = 不含税金额 − 订单成本；毛利率 = 毛利 ÷ 不含税金额；全部按不含税金额计算，避免税费干扰。
- **成本状态三态**：`正常` / `低毛利` / `亏本`，列表与表单颜色标识；毛利率低于最低毛利率阈值标记低毛利（黄色）提醒复核。
- **亏本拦截**：订单亏本时普通销售人员不能确认订单；拥有「可忽略亏本拦截」权限的主管可放行。
- **参数配置**：最低毛利率、附加费用率、是否拦截亏本订单，按公司配置（`res.company` + 设置页透传）。
- **边界**：标准成本为 0 或未维护时行成本为 0、毛利偏高，需先维护产品标准成本；不含税金额为 0 时毛利率按 0 处理，不做除零；本模块为报价/下单环节的预计毛利测算，不是实际成本核算。
- **测试**：4 个单元测试 `0 failed / 0 error`（含无权限组拦截、有权限组放行、阈值重算、除零）。

### 新模块 `cn_account_reconcile 20.0.1.1.0`（depends account, stock, stock_account）

- **成套核对表**：在库存计价凭证、自研收款单、固定资产折旧凭证之上，补一张「业务单据 ↔ 会计凭证」核对表，解决单据与凭证对不上、找不到凭证的问题。
- **取数范围**：库存出入库单按 `stock.move` 汇总收发存金额并反查挂在 move 上的凭证；收款单（`cn.payment.receipt`）单据金额与已生成记账凭证核对；固定资产折旧凭证（`account.asset.line`）纳入核对；收款模块未安装时自动跳过收款类核对。
- **核对状态**：已核对一致 / 金额不符 / 仅草稿凭证 / 未出凭证；草稿凭证单独标注，不计入「已记账」核对口径。
- **汇总与穿透**：单据数、一致/不符/草稿/未出凭证数、单据合计、凭证合计、差异合计；按公司、期间、单据类型过滤，凭证号可穿透跳转。
- **口径**：库存单据金额取 `stock.move` 估价（`value`，缺省时按 数量 × 单价）；凭证金额取关联凭证借方合计；金额容差 0.01 元视为一致。
- **实库验证（<your-db>，2026-12-26）**：156 行（一致 113 / 草稿 12 / 未出凭证 31 / 不符 0），单据合计 1,170,946.22、凭证合计 1,049,884.72、差异 121,061.50。未出凭证行源于上游库存计价凭证链路尚未跑通（产品类别计价方法与存货/成本/差异科目映射主数据未配齐），属上游现状，非本模块缺陷；待自动凭证链路落地后核对状态才会出现「一致/不符」。

### `l10n_cn_plus` 往来账簿成套查询（复用现有报表向导，未新建模块）

- **试算平衡表 `trial_balance`**：按科目汇总期初 / 本期 / 期末借合计、贷合计与差额，`balanced` 判定差额是否为 0。
- **客商往来分类账 `partner_ledger`**：SQL 按 partner 分组，期初 balance、本期 debit/credit、期末 = 期初 + 本期借 − 本期贷，区分客户 / 供应商 / 往来单位，含 `include_zero` 零余额过滤与合计行。
- **模板修复**：新增分支最初用普通 `t-if` 打断了与总账分支 `t-else` 的条件链，非匹配类型落到总账分支导致 `KeyError: 'blocks'`；改为 `<t t-else="" t-if="...">` 形成 if/elif/elif/else 链后修复。
- **实库验证（<your-db>，2026-12-26）**：试算平衡期初 4,121,766.77、本期 6,510,422.28、期末 10,499,289.05，差额全 0、balanced；往来 2 客商（客户 30 笔 410,595.06、供应商 14 笔 96,230.00）合计 506,825.06、44 笔；五类 HTML 报表全部渲染正常，重启 HTTP 200、日志无新错误。

### 其他落地与边界

- **PDF 报表引擎**：远程补装 wkhtmltopdf 0.12.6.1（patched qt）+ 文泉驿正黑中文字体；`get_pdf_engine_state('wkhtmltopdf')` 返回 STATE=ok，标准 QWeb 报表可出 PDF 字节；`base_report_paper_muncher` 未装（商业引擎）。
- **已知问题（待主数据决策）**：资产负债表在演示账套不平（资产 3,287,995.06 vs 负债+权益 2,087,760.49）。根因两层：① BS 前缀映射只按中国准则 4 位编码写，未覆盖 Odoo 标准科目代码；② 损益类期末未结转本年利润，权益侧缺本年利润。需先决定：载入中国科目表，或增强归类兼容标准科目代码 / `account_type`；损益结转口径一并确定。
- **打包前项**：`cn_account_reconcile`、`l10n_cn_plus` 尚缺 i18n `account.pot` 与 `zh_CN.po`；功能冻结后用 `odoo-bin i18n export` 提取，源码 msgid 按惯例统一为英文、`.po` 承载中文。
- **未开发（后续模块）**：出入库自动凭证链路、制造成本归集分摊、采购协同、MRP 排产、委外闭环、专项成本、辅助核算与预算、项目工时、银企直联；CRM / HR / 移动端暂缓。

### 文档

三份指南各补一章：销售订单成本/毛利预警（`sale_order_cost`）、业务单据-凭证核对（`cn_account_reconcile`）、试算平衡表与客商往来分类账（`l10n_cn_plus`）；README 模块清单、目录结构、已验证范围同步更新。

## v1.10.0 — cn_website_seo 网站 SEO / AEO / GEO（2026-12-24）

### 新模块 `cn_website_seo 20.0.1.0.0`（depends website）

- **关键词库 `cn.seo.keyword`**：词的意图（品牌 / 品类 / 长尾 / 问答 / 地域）、优先级、月搜索量、是否面向生成式引擎、关联页面；`page_count` / `title_hits` / `coverage_rate` / `exposure_level`（已铺开 / 部分覆盖 / 待铺）全为计算字段；动作「按标题自动挂页」按页面标题与描述命中自动补齐 `page_ids`。
- **页面级 SEO / AEO / GEO 页签**（`website.page` 扩展）：主关键词、目标关键词、meta 关键词、H1、结构化数据类型、AI 问答目标、页面摘要、canonical、Sitemap 优先级与更新频率、备注；`_cn_analyze()` / `_cn_score()` 出 100 分制分数与问题清单，动作为 `action_seo_rescan()`。
- **评分口径**（原始加权 108 封顶）：标题 15 / 描述 15 / 主关键词 8 / 词进标题 7 / H1 10 / 可索引 10 / JSON-LD 10 / 图片 alt 10 / 正文 10 / Sitemap 5 / 内链 8。定位是内部排序口径，用于决定先改哪页，不等同搜索引擎排名。
- **全站体检 `cn.seo.audit` / `cn.seo.audit.line`**：批次记录体检页数、平均分、及格数（≥80）、待整改数；明细按分升序，`action_view_worst()` 直达最差页；同路径重复页面只体检内容最厚的一条。
- **结构化数据接进核心框架**：覆写 `website._prepare_jsonld_vals()` / `_get_jsonld_dict()`（`website/models/mixins.py` 已有此扩展点），输出 `@graph` = Organization（名称 / logo / 电话 / 邮箱 / 地址 / sameAs）+ WebSite + 当前页节点（可带 `mainEntity` 问答），**不额外插 `<script>`**，避免 head 里出现两段 JSON-LD。
- **robots.txt AI 策略**：`seo_templates.xml` 在核心 `//t[@id='robots_module_rules']` 之后插入 AI 段；三档策略「全部允许 / 选择性 / 全部屏蔽」，默认选择性 = 放行 OAI-SearchBot、ChatGPT-User、PerplexityBot、Claude-SearchBot、Claude-User、Googlebot、Bingbot、Baiduspider，屏蔽 GPTBot、CCBot、Google-Extended、Bytespider、anthropic-ai、meta-externalagent、Applebot-Extended；另可追加自定义规则。
- **llms.txt 生成**：`action_generate_llms_txt()` 按已发布页面生成（标题取组织名、同路径去重、附主要页面 / 常见问答 / 关键词三节），写入 `website.llms_txt`。
- **Sitemap 优先级**：覆写 `website._enumerate_pages()`，用页面上的 `seo_sitemap_priority` / `seo_sitemap_changefreq` 覆盖核心按 `view.priority/32` 的算法；`website.page.write()` 在相关字段变更时清掉核心以 `ir.attachment` 形式存在的 sitemap 缓存（`/sitemap-%`）。
- **爬虫抓取日志 `cn.seo.crawl.log`**：30 条 UA 规则识别机器人、跳过静态资源、只记机器人（真人 UA 不落库）；列表 / 图 / 透视三视图，可按状态归类筛 4xx 死链；「清理 90 天前记录」。
- **菜单**：网站 → 配置 → 「SEO / GEO 优化」（关键词库 / 全站体检 / 爬虫抓取日志），设置统一收拢到「网站 → 设置 → 跟踪与 SEO」。

### 实库验证（<your-db>，网站 `My Website`，`http://<your-host>:8069`）

- 安装 `Module cn_website_seo loaded in 5.87s`，重启后状态 active（服务名 `odoo20`）。
- `/robots.txt`：核心规则后跟 `# ---- cn_website_seo: AI / 生成式引擎爬虫策略（selective）----`，8 条 `Allow: /`、7 条 `Disallow: /`，再回到核心 `# custom`。
- `/contactus` JSON-LD：`@graph` 三节点（Organization 芜湖精工模具有限公司 / WebSite / ContactPage，`mainEntity` = Question「芜湖钣金加工怎么报价？多久出样？」+ acceptedAnswer），页面 head 只有一段 JSON-LD。
- `/sitemap.xml`：`/` priority 1.0 weekly、`/contactus` 0.8 monthly、`/privacy` 0.3 yearly。
- `/llms.txt`：761 字符，3 个主要页面（同路径去重）+ 2 条常见问答 + 6 个关键词。
- 页面体检：首页 85、联系页 90、隐私页 78、感谢页 49；全站批次「全站 SEO 体检（演示）」5 页均分 68.8（及格 2 / 待整改 3，关键词 6）。
- 关键词库 6 条：芜湖钣金加工 / 精密钣金件定制 / 芜湖钣金加工报价 / 精工模具 覆盖率 100%（已铺开），芜湖冲压件供应商 / 钣金加工厂怎么选 0%（待铺）。
- 抓取日志 13 条：Googlebot 3、Bingbot 1、Baiduspider 2（含 `/products/old-line` 404）、YisouSpider 1、GPTBot 1、OAI-SearchBot 1、PerplexityBot 1、ClaudeBot 1、Bytespider 1、SemrushBot 1；真人 UA 未落库。

### 文档

三份指南各补一章：技术文档第 13 章（架构 / 评分口径 / 四个前端扩展点 / 请求三段分流 / 实库口径）、使用指南第 8 章（安装升级 / 三项配置 / 上线验收命令 / 排错表）、用户指南第 11 章（关键词库 / 页签填写 / 体检 / llms.txt 与 robots / 看日志 / 提示处理）。

## 历史版本（开库前）

| 模块 | 版本 | 要点 |
|---|---|---|
| cn_payment_collection | 20.0.1.5.0 | 静态码收款、支付宝/微信回调、自动记账、账单导入对账 |
| cn_payment_collection | 20.0.1.3.1 | 名称与收款方式字段迁移脚本（`migrations/20.0.1.3.1`） |
| l10n_cn_plus | 20.0.1.0.1 | 中国式凭证三签、中文账簿、资产负债表/利润表、期末结转 |
| filing_management | 20.0.1.0.0 | 备案台账、两级审批、到期预警、备案登记表 PDF |
| mes_pipeline | 20.0.1.0.0 | 27 道工序扫码防错、工艺指南按岗位上发与阅读确认 |
| doubao_ai_manager | 20.0.1.0.0 | 四类自动对账、客户来信 AI 客服、知识库 |
| filing_management_contract/project/asset | 20.0.1.0.0 | 备案与订单、项目、资产的关联页签 |
