# 网站 SEO / AEO / GEO 优化（cn_website_seo）

Odoo 20 网站模块的搜索引擎优化扩展：**关键词曝光率 + 页面体检 + 结构化数据 + 爬虫抓取留痕**。
许可 LGPL-3；依赖 `website`；不依赖任何企业版模块。

## 1. 装了什么

| 能力 | 落地物 | 解决什么 |
|---|---|---|
| 关键词库与曝光率 | `cn.seo.keyword` | 一个词铺了几页、几页标题命中，覆盖率一眼可见 |
| 页面 SEO 字段 | `website.page` 扩展（`seo_*`） | 主关键词、H1、AI 问答目标、Schema 类型、Sitemap 优先级 |
| 0-100 体检 | `seo_score` / `seo_issues`（实时算） | 标题/描述长度、关键词命中、图片 alt、正文体量、内链 |
| 全站体检批次 | `cn.seo.audit` / `cn.seo.audit.line` | 一次跑全站，按分排序看最差页面，改完可复跑留档 |
| 结构化数据 | `Website._prepare_jsonld_vals()` / `_get_jsonld_dict()` 覆写 | 接进核心 JSON-LD 框架，head 输出 Organization / WebSite / BreadcrumbList / WebPage（有 AI 问答目标时升 FAQPage），不再重复插第二个 script |
| AI 爬虫策略 | `robots_ai_policy` 模板 + 网站字段 | 放检索型 AI（OAI-SearchBot / PerplexityBot），挡训练型（GPTBot / CCBot / Bytespider） |
| llms.txt | `website.action_generate_llms_txt()` | 按已发布页面生成站点说明，生成式引擎抓取前先读它 |
| Sitemap 细化 | `_enumerate_pages` 覆写 + 缓存失效 | 每页可设 priority / changefreq，改完立即清掉核心的 sitemap 缓存 |
| 抓取日志 | `cn.seo.crawl.log` + `ir.http` 三处钩子 | 哪个机器人、哪条路径、什么状态码、多少毫秒，按机器人看抓取成功率 |

## 2. 体检口径（100 分）

| 项 | 分 | 规则 |
|---|---|---|
| SEO 标题 | 15 | 15-60 字满分，超长/过短 8 分，缺失 0 |
| SEO 描述 | 15 | 60-160 字满分，缺失 0 |
| 主关键词 | 8 | 填了即得分 |
| 关键词进标题 | 7 | 标题含主关键词 |
| H1 | 10 | `seo_h1` 或页面内 `<h1>` 存在 |
| 可索引 | 10 | `website_indexed = True` |
| 结构化数据 | 10 | `seo_schema_type != none` |
| 图片 alt | 10 | 按 alt 覆盖率折算；无图页给 5 |
| 正文体量 | 10 | ≥300 字满分，≥150 字 6 分 |
| Sitemap 优先级 | 5 | `seo_sitemap_priority > 0` |
| 站内链接 | 8 | ≥3 条满分，1-2 条 4 分 |

合计上限 100（原始加权 108，做封顶）。60 以下标红、80 以下标黄。

## 3. 前台输出

* `GET /robots.txt`：原有规则 + `# ---- cn_website_seo: AI / 生成式引擎爬虫策略 ----` 段 + 自定义规则；`Sitemap:` 行仍由核心模板输出。
* `GET /llms.txt`：核心路由渲染 `website.llms_txt`，本模块提供一键生成（标题取组织名，同路径重复页面自动去重，附常见问答与关键词）。
* `GET /sitemap.xml`：`<priority>` / `<changefreq>` 取页面字段；核心把渲染结果缓存在 `ir.attachment`，本模块在页面写改时自动清缓存。
* 任意页面 `<head>`：核心那一段 `<script type="application/ld+json">`，`@graph` 含组织、站点、面包屑、当前页。

## 4. 爬虫日志的工作方式

Odoo 20 里有 controller 的请求走 `ir.http._dispatch`，而 **website.page 页面没有 controller，走的是 `_serve_fallback`**；4xx/5xx 走 `_handle_error`。三处都要挂，否则首页、联系页这类爬虫最爱抓的页面一条都记不下来。

* 正常请求：`_dispatch` / `_serve_fallback` 结束后，在**独立 savepoint** 里写一条日志，异常只记 debug。
* 错误分支：`_handle_error` 时主事务马上回滚，所以用**独立 cursor 立即提交**，日志不会跟着业务一起消失。
* UA 命中 30 条规则（Googlebot / Bingbot / Baiduspider / GPTBot / OAI-SearchBot / ClaudeBot / PerplexityBot / Bytespider 等）才记；静态资源（`/web/assets`、`/static/`、`/web/image`）跳过。

自测：

```bash
curl -A "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)" http://<host>:8069/ -I
curl -A "GPTBot/1.0" http://<host>:8069/llms.txt
```

然后到「网站 → 配置 → SEO / GEO 优化 → 爬虫抓取日志」看留痕。

## 5. 安装

```bash
sudo -u odoo /opt/odoo20/venv/bin/python /opt/odoo20/server/odoo-bin \
  -c /opt/odoo20/config/odoo.conf -d <db> -i cn_website_seo --stop-after-init
```

装完在「网站 → 配置 → 设置 → Tracking & SEO」里能看到四组新设置项；`website.page` 表单多一个「SEO / AEO / GEO」页签。

## 6. 口径上的取舍

* **不自己发 sitemap**：核心已有 `/sitemap.xml`，覆写 `_enumerate_pages` 注入优先级即可，避免两套 sitemap 打架；同时负责清核心的 sitemap 附件缓存，改完立刻生效。
* **不覆盖 canonical**：核心已按 `website._get_canonical_url()` 输出；本模块只在页面填了 `seo_canonical_url` 时给出人工参考值，不改写核心输出。
* **结构化数据接核心框架**：不再自建 `<script>` 标签，而是在 `_prepare_jsonld_vals()` / `_get_jsonld_dict()` 里补料，避免一段页面两段 JSON-LD。
* **页面域要带 `website_id = False`**：Odoo 建站时默认页面的 `website_id` 是空的，只按 `website.id` 搜会漏掉全站页面。
* **日志只记机器人**：真人访问不落库，避免把网站流量表变成第二份 analytics。
* **评分是内部口径**：用来排优先级和复查，不等于搜索引擎排名。
