# 豆包AI管理（doubao_ai_manager）

Odoo 20 模块：把「财务-销售-仓库」三账对齐与「客户来信自动应答」做成一个运营中台。
AI 能力接火山方舟（豆包）的 OpenAI 兼容接口，未配置密钥时自动降级为 FAQ 关键字匹配，不影响业务流程。

当前版本 **20.0.1.1.0**：新增调用日志、失败重试、熔断、可维护提示词模板、工单响应时限与「存为知识库」，并把模块图标换成「豆包工作模式」公文包标识。

---

## 一、安装

```bash
# 模块放在自定义 addons 目录，加入 addons-path 后安装
python -m odoo --addons-path="odoo/addons,/path/custom_addons" \
    -d <数据库> --db_user=<数据库用户> -i doubao_ai_manager --stop-after-init
```

依赖：`base, mail, account, sale, purchase, stock, stock_account`。
安装后菜单在「豆包AI管理」：自动对账（对账批次 / 差异明细 / 对账规则）、AI 客服（客服工单 / 知识库）、配置（AI 设置 / 提示词模板）、运行监控（AI 调用日志）。

初始数据：4 条对账规则、5 条客服知识库、2 条提示词模板、3 个定时任务（每日对账、每 5 分钟扫描来信、每日清理调用日志）。

## 二、自动对账

四条规则，代码里分别是 `_check_sale_invoice / _check_sale_payment / _check_purchase_bill / _check_stock_ledger`：

| 规则 | 抓什么 | 判定口径 |
| --- | --- | --- |
| 销售订单 ↔ 已开票 | 少开票、多开票、红字未核销、确认后长期未开票 | 订单金额（折公司币）与已过账发票 `amount_total_signed` 之和比较；差额超过容差生成「开票金额差异」；`invoice_status='to invoice'` 且距下单超过 `days_window` 天生成「逾期未开票」 |
| 销售发票 ↔ 已收款 | 逾期应收、部分收款、已收款未核销 | 已过账 `out_invoice` 中 `payment_state in (not_paid, partial, in_payment)` 且到期日早于 `date_to - days_window` 天；`in_payment` 归为「收款未核销」 |
| 采购订单 ↔ 收货 ↔ 应付 | 货到票未到、票到货未到、收货与开票数量不一致 | `receipt_status` 与 `invoice_status` 组合判断；行级 `qty_received` 与 `qty_invoiced` 差额超过数量容差生成「数量差异」 |
| 库存估值 ↔ 存货总账 | 财务存货科目与仓库估值不一致 | 用 `res.company.get_inventory_value(at_date)`（Odoo 20 由库存移动实时估值）取每个存货科目金额，与 `account.move.line` 已过账累计余额比对 |

执行方式：

* 每日 00:00 后定时任务 `cron_run_daily` 以「昨天」为期末、按 `days_window` 回看生成批次并自动执行；
* 也可在规则表单点「立即对账」、或在批次上手动建单后点「执行对账」；
* 每条差异带严重度（提示/关注/严重）、期望金额、实际金额、差异金额、处理建议，可「忽略」「标记已处理」，并一键「打开源单据」；
* 批次执行完会调用 AI 生成一段中/英文结论文本（无密钥时用模板生成）。

差异金额合计 = 各差异行 `|差异金额|` 求和，用于快速衡量本期账务健康度；`critical_count` 用于列表标红。

## 三、自动客服

1. **建单**：定时任务 `_cron_scan_incoming` 每 5 分钟扫 `mail.message` 中 `message_type='email'`（Odoo 20 中该类型即“Incoming Email”）、来源模型在配置白名单内（默认 `sale.order,account.move,purchase.order,project.task`）、发件人是客户且近 30 分钟内的来信，生成 `doubao.cs.ticket`。
   `mail_message_id` 上有唯一约束，同一封来信不会重复建单；内部员工的来信会被跳过。
2. **生成答复**：`doubao.ai.service.generate_customer_reply` 先按关键词检索知识库，再把「客户问题 + 单据上下文（金额/状态/到期日等）+ 命中知识库」交给大模型，要求返回 JSON：`{"reply", "confidence", "need_human", "matched_faq"}`。
3. **三种模式**（配置里的「自动客服模式」）：
   * `off`：只建单不回复；
   * `draft`：生成草稿，人工确认后发；
   * `auto`：置信度 ≥ 阈值且 `need_human=false` 时直接发送，否则转「待人工」。
4. **发送**：`_post_reply` 在原单据调用 `message_post(subtype='mail.mt_comment', partner_ids=[客户])`，Odoo 走标准邮件通知；找不到原单据时回退到 `mail.mail` 直接发到 `email_from`。回复同时在工单 chatter 留痕。
5. 人工可「接管」「改写最终回复」「关闭」，字段级权限不做额外限制，靠菜单 + 记录规则做公司隔离。

## 四、AI 配置

「配置 → AI 设置」写 `ir.config_parameter`：

| 键 | 说明 |
| --- | --- |
| `doubao_ai.enabled` | 1/0 |
| `doubao_ai.base_url` | 默认 `https://ark.cn-beijing.volces.com/api/v3` |
| `doubao_ai.api_key` | 方舟 API Key |
| `doubao_ai.model` | 推理接入点 ID 或模型名 |
| `doubao_ai.temperature` / `doubao_ai.timeout` | 采样温度、超时秒数 |
| `doubao_ai.auto_reply_mode` | off / draft / auto |
| `doubao_ai.auto_reply_threshold` | 自动发送置信度阈值，默认 0.7 |
| `doubao_ai.cs_models` | 监听来信的模型白名单 |
| `doubao_ai.retries` | 失败重试次数，默认 2（仅网络错误与 408/409/425/429/5xx） |
| `doubao_ai.fail_streak_limit` | 熔断阈值：窗口内真实失败达到该次数即停外呼，0 关闭 |
| `doubao_ai.circuit_minutes` | 熔断统计窗口，默认 10 分钟 |
| `doubao_ai.sla_hours` | 工单响应时限，默认 24 小时，超时列表标红 |
| `doubao_ai.log_keep_days` | 调用日志保留天数，默认 90，0 永久保留 |

设置页面有「测试连接」，会真实调一次 `/chat/completions`，回显模型、耗时、HTTP 码与返回内容，失败时给出错误原因；「查看测试日志」直接筛出 `purpose=test` 的调用记录。

## 五、稳定性、日志与提示词（20.0.1.1.0）

### 5.1 调用日志 `doubao.ai.log`

每次外呼（含未发出去的本地拦截）都落一条：`purpose`（客服答复/对账结论/连接测试）、`model`、`success`、`duration_ms`、`attempt`、`http_status`、`prompt_tokens`/`completion_tokens`/`total_tokens`、`error`、`request_excerpt`/`response_excerpt`。

- 列表整行标红即失败，`错误` 列直接给原因；支持「仅失败」「真实外呼失败」「今天」筛选，以及用途/模型/日期分组。
- 图表与透视表视图按用途看调用量与平均耗时，用于判断成本与稳定性。
- 每日定时任务按 `log_keep_days` 清理。

### 5.2 重试与熔断

`_chat_ex()` 是唯一外呼出口：`enabled && api_key && base_url` 不全时直接留「本地拦截」日志返回 `None`；否则检查熔断，再按 `retries` 重试（退避 1s/2s/3s 封顶），最终成功或失败都写日志。

熔断只统计 `success=False 且 http_status>0` 的真实失败，避免「没配 Key」把熔断打满。命中熔断时该次调用 0 耗时、无网络流量，日志 `error` 以「熔断中」开头，业务侧继续走 FAQ/模板降级——批量处理 100 封来信时不会变成 100 次 30 秒超时。

### 5.3 提示词模板 `doubao.prompt.template`

「配置 → 提示词模板」维护 `cs_reply`（客服答复）与 `reconcile_summary`（对账结论），改完保存下一张单立即生效。按 `code` 取启用中的模板，缺失或停用时回落到代码内置文案，因此模板是可选覆盖而非硬依赖。

客服模板必须保留「只输出一个 JSON 对象」及格式示例，否则拿不到 `confidence`，工单会退回知识库/模板答复。

### 5.4 工单侧新增

- `confidence_level`：按 `auto_reply_threshold` 切成 高/中/低，与 auto 模式判定口径一致；
- `is_stale` / `age_hours`：超过 `sla_hours` 未回复即标红，支持 `[('is_stale','=',True)]` 搜索；
- `action_regenerate_replies()`：列表勾选批量重算，跳过已回复/已关闭；
- `action_save_as_faq()`：把工单问题与最终回复沉淀为知识库条目（关键词按标点切词、长度 ≥2、去重截断），并回填 `matched_faq_id`；
- `action_mark_needs_human()`：一键转人工。

## 六、已实现与边界

已实现：四类对账 + 差异闭环 + 每日定时；来信建单 + FAQ/大模型答复 + 三档自动策略 + 人工接管；调用日志 + 重试/熔断 + 可维护提示词 + 工单 SLA 与知识库沉淀。

边界与注意：

* 库存总账对账依赖「已配置存货计价科目」，未配置时返回一条「未配置存货科目」提示，不报错；
* 采购行的 `qty_invoiced` 若目标版本字段缺失会自动按 0 处理（代码内 `if 'qty_invoiced' in line._fields`）；
* 大模型调用失败（网络/额度/密钥错）一律降级为 FAQ 或模板，不阻塞建单与对账；
* 客户来信依赖 Odoo 邮件网关已正常收信；`cs_models` 里可加自定义模型（如 `helpdesk.ticket`），不在白名单的来信不建单。

## 七、权限

* `豆包AI专员`：跑对账、处理差异、答复工单，知识库、规则、提示词模板、调用日志只读；
* `豆包AI主管`：额外维护规则、知识库、提示词模板、AI 设置；
* 除知识库/规则/批次外，差异明细按公司记录规则隔离；调用日志与提示词模板同样带 `company_id` 记录规则。

## 八、实测记录（Odoo 20 企业版源码 / 真库）

在 Ubuntu 上的 Odoo 20 环境（PostgreSQL 16 + venv）安装并跑通：

| 项 | 结果 |
| --- | --- |
| 模块安装 | `doubao_ai_manager` installed，4 条规则 / 5 条知识库 / 2 个定时任务全部生成 |
| 视图 | list / form / kanban / search 全部通过 Odoo 20 的 RELAXNG 校验 |
| 销售-开票 | 确认 12 天未开票 → `to_invoice`；只开一半 → `invoice_diff`（差异 115.00） |
| 销售-收款 | 到期日改到 20 天前 → `overdue_receivable` |
| 采购/库存 | 采购单确认后跑规则无异常；库存规则在未配置存货科目时返回 `no_stock_account` 提示 |
| 客服草稿 | 无 API Key 时降级命中知识库「发货时效」，confidence 0.55，state=drafted |
| 客服发送 | `action_send_reply` → state=sent，原销售订单 chatter 增加一条消息 |
| 来信建单 | 造一封 `message_type='email'` 的入站邮件 → 自动生成 `CS/2026/0002`，命中「发票开具」 |
| 设置向导 | `execute()` 写入 `ir.config_parameter`，`default_get` 能正确回显 |
| 升级 20.0.1.1.0 | 模块加载 4.49s / 873 查询，无 ERROR；新增表、菜单、视图全部通过校验 |
| 调用日志 | 未配置 Key 时 `_chat_ex` 仍落 `purpose=test` 日志，`error`=「未启用大模型，或未填写 API Key / 接口地址」 |
| 熔断 | 造 5 条 `http_status=500` 日志后 `_circuit_open()` 返回 True（计数 5），熔断期调用 0 耗时 |
| 提示词模板 | 安装生成 2 条；`_system_prompt('cs_reply', ...)` 取到 271 字；编码不存在时回落 `FALLBACK` |
| 工单沉淀 | `action_save_as_faq` 生成条目，关键词「测试,多久能发货,你好,…」截断 200 字，工单回填 `matched_faq_id` |
| 工单列表 | `confidence_level` 随 0.82/0.35 切「高/低」；`is_stale` 筛选可用，未超时工单不入选 |

### 踩到的 Odoo 20 兼容点

1. 搜索视图里的 `<group>` **不能带 `expand` 属性**，否则整份视图校验失败（`Invalid attribute expand for element group`）；分组过滤器直接放 `<group><filter context="{'group_by': ...}"/></group>` 即可。
2. 数据文件里 Html 字段**不能内嵌 `<p>` 等元素**，会报 `Element odoo has extra content: data`；写成纯文本即可。
3. `stock.valuation.layer` 在本版本已不存在，库存估值走 `res.company.get_inventory_value(at_date)` + `product.product.total_value`。
4. `mail.message.message_type` 的 `'email'` 就是「Incoming Email」（入站），出站群发是 `'email_outgoing'`，据此区分来信不会误判。
5. `ir.config_parameter` 的 `_clear_cache_name = 'stable'`，写入后缓存自动失效，改 AI 配置不用重启服务。

### 部署注意（HTTP 访问）

用 `http://IP:8069` 访问时，浏览器判定为非安全上下文，`navigator.clipboard` 为 `undefined`，而 `web_tour/static/src/tour_helpers/tour_helpers_clipboard.js` 在模块顶层直接读 `navigator.clipboard.writeText`，会让整个模块加载失败，前端弹出 `UncaughtClientError`。处理办法是给该文件加保护（`clipboard?.writeText` + 方法内判空），然后删掉 `ir_attachment` 里旧的 `web_tour.interactive.min.js` 让资产重编；长期方案是上 HTTPS。


