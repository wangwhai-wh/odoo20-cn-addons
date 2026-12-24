# cn_website_seo（网站 SEO / AEO / GEO 优化）实施说明 — 20.0.1.0.0

给 Odoo 20 自带网站加一层**搜索引擎 + 生成式引擎（AI 搜索）优化**能力：关键词曝光率、页面体检、结构化数据、robots AI 策略、llms.txt、Sitemap 优先级、爬虫抓取留痕。依赖仅 `website`（20.0.1.0），不依赖任何企业版模块，许可 LGPL-3。

## 一、业务口径

| 需求 | 落点 |
| --- | --- |
| 一个关键词铺了几页、几页标题命中 | `cn.seo.keyword`：覆盖页面数 / 标题命中页数 / 标题覆盖率 % / 曝光状态（已铺开 / 部分覆盖 / 待铺） |
| 每页到底哪里不达标 | `website.page.seo_score`（0-100 实时算）+ `seo_issues`（问题清单）+ `seo_stats`（正文/图片/内链统计） |
| 一次跑全站、留档、能复查 | `cn.seo.audit` + `cn.seo.audit.line`：批次、平均分、及格页数、待整改页数、按分排序 |
| 让 AI 搜索认识公司实体 | 核心 JSON-LD 框架内补 Organization / WebSite / BreadcrumbList / WebPage（有问答目标时带 FAQ 结构） |
| 允许 AI 检索、禁止白嫖训练 | `/robots.txt` 追加 AI 段：允许 OAI-SearchBot / ChatGPT-User / PerplexityBot / Claude-SearchBot / Claude-User / Googlebot / Bingbot / Baiduspider；禁止 GPTBot / CCBot / Google-Extended / Bytespider / anthropic-ai / meta-externalagent / Applebot-Extended |
| 给生成式引擎的站点摘要 | `/llms.txt` 按已发布页面一键生成：组织名 + 一句话简介 + 主要页面 + 常见问答 + 关键词 |
| Sitemap 告诉爬虫哪页重要 | `website.page.seo_sitemap_priority` / `seo_sitemap_changefreq` → `/sitemap.xml` 的 `<priority>` / `<changefreq>` |
| 到底有没有被抓、抓没抓到死链 | `cn.seo.crawl.log`：机器人 / 类别 / 路径 / 状态码 / 状态归类 / 耗时 / 来源 IP，按机器人、按路径看图看透视 |

## 二、模型

### 1. 关键词库 `cn.seo.keyword`

| 字段 | 说明 |
| --- | --- |
| `name` / `website_id` | 关键词、归属站点 |
| `intent` | 品牌词 / 产品品类词 / 长尾词 / 问答词（AEO/GEO）/ 地域词 |
| `priority` | 高 / 中 / 低 |
| `monthly_volume` | 月搜索量（人工填，用来排优先级） |
| `ai_target` | 是否值得专门喂给生成式引擎 |
| `page_ids` | 铺在哪些页面 |
| `page_count` / `title_hits` / `coverage_rate` | 计算字段：覆盖页数、标题命中页数、覆盖率 |
| `exposure_level` | 计算字段：已铺开（100%）/ 部分覆盖（>0）/ 待铺（0） |

动作：**按标题自动挂页**（按页面标题/描述里是否出现该词自动挂 `page_ids`）、**打开覆盖页面**。

### 2. 页面扩展 `website.page`

SEO 字段：`seo_keyword_ids`、`seo_primary_keyword`、`seo_h1`、`seo_target_question`、`seo_summary`、`seo_schema_type`（WebPage / Article / FAQPage / Product / AboutPage / ContactPage / 无）、`seo_canonical_url`、`seo_sitemap_priority`、`seo_sitemap_changefreq`、`seo_notes`。

体检字段：`seo_score`、`seo_issues`、`seo_stats`（实时计算）、`seo_last_scan`。

动作：**重新体检本页**（`action_seo_rescan`）。

体检口径（满分 100，原始加权 108 后封顶）：

| 项 | 分 | 规则 |
| --- | --- | --- |
| SEO 标题 | 15 | 15-60 字满分；超长/过短 8 分；缺失 0 |
| SEO 描述 | 15 | 60-160 字满分；缺失 0 |
| 主关键词 | 8 | 填了即得分 |
| 关键词进标题 | 7 | 标题含主关键词 |
| H1 | 10 | `seo_h1` 或页面内 `<h1>` |
| 可索引 | 10 | `website_indexed = True` |
| 结构化数据 | 10 | `seo_schema_type ≠ 无` |
| 图片 alt | 10 | 按 alt 覆盖率折算；无图页给 5 |
| 正文体量 | 10 | ≥300 字满分；≥150 字 6 分 |
| Sitemap 优先级 | 5 | `seo_sitemap_priority > 0` |
| 站内链接 | 8 | ≥3 条满分；1-2 条 4 分 |

### 3. 全站体检 `cn.seo.audit` / `cn.seo.audit.line`

批次字段：`name`、`website_id`、`audit_date`、`page_count`、`avg_score`、`pass_count`（≥80）、`fail_count`、`keyword_count`、`state`。
明细字段：`url`、`title`、`score`、`title_len`、`desc_len`、`char_count`、`issues`。

动作：**重新体检**（`action_run_audit`）、**看待整改页面**（`action_view_worst`，按分升序）。同路径的重复页面（模板重复页）只体检内容最厚的一条，避免均值被空页拖低。

### 4. 抓取日志 `cn.seo.crawl.log`

`bot_name` / `bot_family`（搜索引擎 / 生成式 AI / 社交预览 / SEO 工具）/ `user_agent` / `path` / `http_status` / `status_class`（2xx / 3xx / 4xx / 5xx）/ `duration_ms` / `remote_ip` / `lang` / `website_id`。
视图：列表、图、透视；动作 **清理 90 天前记录**。

### 5. 网站设置 `website`

`seo_enable_jsonld`、`seo_org_name` / `seo_org_phone` / `seo_org_email` / `seo_org_address` / `seo_org_logo_url` / `seo_org_same_as`；`seo_ai_policy`（selective / allow / block）、`seo_ai_allow_bots`、`seo_ai_block_bots`、`seo_extra_robots`；`seo_llms_summary`、`seo_llms_txt`；`seo_track_bots`。

动作：**按已发布页面生成 llms.txt**、**运行全站 SEO 体检**。

## 三、前端输出（Odoo 20 实测）

| 路径 | 输出 |
| --- | --- |
| `/robots.txt` | 核心规则 + `# ---- cn_website_seo: AI / 生成式引擎爬虫策略（selective）----` 段，逐条 `User-agent: OAI-SearchBot` / `Allow: /`（8 个），随后 `Disallow: /` 段（训练型 7 个），再回到核心 `# custom` |
| `/llms.txt` | `# 组织名` + `> 一句话简介` + `## 主要页面`（同路径去重）+ `## 常见问答` + `## 关键词` |
| `/sitemap.xml` | 每页 `<priority>` / `<changefreq>` 取自页面字段；写改页面时自动清核心的 sitemap 附件缓存，立即生效 |
| 任意页面 `<head>` | 核心 `application/ld+json` 的 `@graph`：Organization（名称/logo/电话/邮箱/地址/sameAs）+ WebSite + 当前页（`@type` 取页面设置，带 `mainEntity` 问答） |

## 四、实现要点（踩过的坑）

1. **`ir.http._dispatch` 签名**：Odoo 20 是 `@classmethod def _dispatch(cls, endpoint)`，不是 `(self, rule, args)`；写错直接全站 500。
2. **页面请求不走 `_dispatch`**：`website.page` 没有 controller，走 `_serve_fallback`，**必须单独挂钩子**，否则首页、联系页这类最常被抓的页面一条日志都没有。
3. **4xx/5xx 要独立事务**：`_handle_error` 之后主事务会回滚，用 `registry.cursor()` 另开 cursor 立即提交，死链才留得下来。
4. **页面域要带 `website_id = False`**：建站默认页面的 `website_id` 是空的，只按 `website.id` 搜会漏掉全站页面（JSON-LD、llms.txt、体检、自动挂页全部受影响）。
5. **sitemap 有附件缓存**：核心把渲染结果存成 `ir.attachment`（`/sitemap-<id>-<hash>.xml`），改优先级不清缓存要等过期，模块在 `website.page.write` 里自动清。
6. **结构化数据不要重复插**：核心 `<head>` 已有一段 JSON-LD，正确做法是覆写 `_prepare_jsonld_vals()` / `_get_jsonld_dict()` 补料，而不是再加一个 `<script>`。
7. **多语言**：`website_meta_*` 是可翻译字段，后台中文界面会读 `zh_CN` 译文；演示数据要中英双语一起写，否则后台看到的描述长度和前台不一致。
8. **搜索视图 RelaxNG 校验**：`<group string="..." expand="0">` 在 search view 里非法（`group` 只允许 name/colspan/rowspan/fill/height/width/color/invisible），会报 `Invalid view`；过滤分组要提到 `<search>` 顶层。

## 五、实库验证（`odoo20`，2026-12-24）

1. 安装：`Module cn_website_seo loaded in 5.87s`，无报错；重启服务名 `odoo20`。
2. `/robots.txt`：AI 段 15 行（8 允许 + 7 禁止）位于核心 `# custom` 之前。
3. `/contactus` 的 JSON-LD：`@graph` 三节点，Organization 带电话/邮箱/地址/sameAs，ContactPage 带 `mainEntity` 问答。
4. `/sitemap.xml`：`/` priority 1.0 weekly、`/contactus` 0.8 monthly、`/privacy` 0.3 yearly。
5. `/llms.txt`：761 字符，含 3 个主要页面、2 条问答、6 个关键词。
6. 页面体检：首页 85、联系页 90、隐私页 78、感谢页 49；全站体检 5 页均分 68.8（及格 2 / 待整改 3）。
7. 关键词库 6 条：4 条覆盖率 100%（已铺开），2 条 0%（部分覆盖）。
8. 抓取日志：13 条留痕，覆盖 Googlebot / Bingbot / Baiduspider / YisouSpider / GPTBot / OAI-SearchBot / PerplexityBot / ClaudeBot / Bytespider / SemrushBot，其中 `Baiduspider → /products/old-line` 记到 404（4xx 客户端错误），真人 UA 不落库。

## 六、安装与升级

```bash
# 首次安装
sudo -u odoo /opt/odoo20/venv/bin/python /opt/odoo20/server/odoo-bin \
  -c /opt/odoo20/config/odoo.conf -d <db> -i cn_website_seo --stop-after-init
# 升级
... -u cn_website_seo --stop-after-init
sudo systemctl restart odoo20
```

装完位置：「网站 → 配置 → SEO / GEO 优化」（关键词库 / 全站体检 / 爬虫抓取日志）+「网站 → 配置 → 设置 → 网站 → 跟踪与 SEO」四组设置项 + 页面表单「SEO / AEO / GEO」页签。

## 七、使用顺序（给运营）

1. 设置页填组织名称、电话、邮箱、地址、社媒链接，选 AI 爬虫策略（默认「选择性」）。
2. 关键词库建词（词意图 + 月搜索量 + 优先级），用「按标题自动挂页」把现有页面挂上。
3. 逐个页面进「SEO / AEO / GEO」页签：填标题/描述/主关键词/H1/AI 问答目标，设 Sitemap 优先级。
4. 跑一次「全站 SEO 体检」，从「看待整改页面」里挑低分页改；改完「重新体检本页」。
5. 点「按已发布页面生成 llms.txt」。
6. 一周后看「爬虫抓取日志」：4xx 的路径要补跳转或重写页面；抓取量突然归零要查 robots。
