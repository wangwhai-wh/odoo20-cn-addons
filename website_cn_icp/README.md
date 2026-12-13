# 网站备案页脚（website_cn_icp）

给企业官网页脚加**ICP 备案号**与**公安网备号**，两个号码可点击跳转官方查询入口；备案信息在「网站 → 配置 → 备案信息」里维护，并可复用备案台账数据，不用重复录入。

## 功能

- 页脚按「语言切换 → 版权© → ICP 备案号 → 公安备案号」顺序输出，每条独立成行、号码不折行；
- 两个号码分别链接到 `https://beian.miit.gov.cn/` 与 `https://beian.mps.gov.cn/#/query/webSearch`（可改）；
- `website` 记录新增「备案信息」页签：ICP 备案号、ICP 查询链接、关联备案记录、公安备案号、公安查询链接；
- `cn_icp_text` 计算字段实现「手填优先、台账兜底」：手填了就用手的，没填自动取关联备案记录的 `外部备案号`；
- 关联备案记录下拉只列 `filing.category.code = WEB_ICP` 的台账，避免挂错类型。

## 字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `cn_icp_no` | Char | ICP 备案号，如 `皖ICP备2026000123号-1` |
| `cn_icp_url` | Char | ICP 查询链接，默认工信部 |
| `cn_police_no` | Char | 公安备案号，如 `皖公网安备 34020202000123号` |
| `cn_police_url` | Char | 公安查询链接，默认公安部 |
| `cn_filing_record_id` | Many2one `filing.record` | 关联备案台账（限 `WEB_ICP`） |
| `cn_icp_text` | Char（compute） | 页脚实际显示值 |

## 安装

```bash
sudo -u odoo python3 -m odoo -c /etc/odoo/odoo.conf -d <数据库> -i website_cn_icp --stop-after-init
```

依赖 `website`、`filing_management`。`website` 未安装时先装 `website`（社区版自带）。

## 使用

1. 「备案管理 → 备案类型」确认有代码 `WEB_ICP` 的类型（安装 `filing_management` 时已初始化）；
2. 「备案管理 → 备案台账」建一条网站备案，填 `外部备案号`；
3. 「网站 → 配置 → 备案信息」打开站点，在「备案信息」页签填号码或选关联台账；
4. 前台刷新首页，页脚出现两个备案号，点击跳转官方查询；
5. 菜单属于「网站 → 配置」，只有网站管理员（`Role / Administrator`）可见。

## 实现要点（Odoo 20）

- 页脚模板继承 `website.layout`（不是 `web.frontend_layout`），这样上下文自带 `website` 变量；用 `t-if="website and (...)"` 判断，避免 `/zh_CN` 等非网站路由报 `Request object has no attribute website`；
- 版权列 `div[name=footer_copyright_col]` 带 `d-flex flex-column-reverse`，DOM 顺序与视觉相反：要显示在最下方必须插到 `*[1]` 的 **before**；
- 容器加 `d-flex flex-wrap gap-2`，每条链接加 `text-nowrap`，否则长号码会被压成两行；
- 管理动作 `view_mode` 必须是 `list,form`，写 `tree,form` 在 Odoo 20 会白屏（`View types not defined tree`）。

## 验证

```bash
# 带会话 cookie 请求首页，断言页脚存在
curl -s -b cookie.txt http://<host>:8069/ | grep -o "皖ICP备[0-9]*号-[0-9]*"
```