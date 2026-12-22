# 变更记录

## 2026-12-22 · v1.3.0 固定资产模块（account_asset 社区平替）

- 新增 `account_asset` 20.0.1.0.0：企业版 `account_asset` 的开源平替，模块技术名保持一致，`filing_management_asset` 可直接安装，无需企业版授权。
- 数据模型：`account.asset`（卡片，chatter + 活动，状态 `draft/open/paused/close`）、`account.asset.line`（折旧明细，`draft` 待计提 / `review` 凭证待审核 / `posted` 已计提）、`account.asset.category`（类别默认折旧政策与科目）；`account.move` 增加 `asset_id`、`asset_line_id` 反查。
- 折旧：直线法与双倍余额递减法；按月 / 季 / 年计提；计划按「入账日 + N 期取期末」，末期吸收尾差；凭证 `move_type=entry`，借 `660200 折旧费用` / 贷 `151100 累计折旧`。
- 中国凭证审核衔接：命中 `l10n_cn_plus` 的 `cn_require_voucher_review` 时，折旧先建草稿凭证并把折旧行置「凭证待审核」，他人审核记账后通过「同步凭证状态」或 `action_sync_state()` 转「已计提」；新增每日定时任务「固定资产：自动计提到期折旧」（先同步、再计提到期行）。
- 安装初始化 `post_init_hook`：补齐科目 `151100` / `660200`，建默认类别「MACH 机器设备」，无资产时创建 3 张示例资产。
- 新增文档 `docs/account_asset-实施说明.md`（折旧口径、审核链路、演示数据、Odoo 20 定制库踩坑），补全模块 README；仓库 README 模块清单、安装顺序、目录结构与已验证范围同步更新。

## 2026-12-13 · v1.2.0 豆包模块加强 + 工作模式图标

- `doubao_ai_manager` 20.0.1.1.0：新增 `doubao.ai.log` 调用日志（用途/模型/耗时/HTTP/重试次数/tokens/错误原文），列表整行标红、图表与透视表按用途看调用量与耗时，每日定时按保留天数清理。
- 新增失败重试（网络错误与 408/409/425/429/5xx，退避 1s/2s/3s 封顶）与熔断（窗口内真实失败达阈值即停外呼），熔断只统计 `http_status>0` 的失败，避免「没配 Key」误伤。
- 新增 `doubao.prompt.template` 提示词模板（内置 `cs_reply`、`reconcile_summary`），改口径不用改代码；模板缺失或被停用时回落代码内置文案。
- 工单新增 `confidence_level` 置信档（高/中/低，与 auto 模式同阈值）、`age_hours`、`is_stale` 超时未回复（可筛选、列表标红），以及「批量重算草稿」「存为知识库」「标记待人工」。
- 新增菜单「配置 → 提示词模板」「运行监控 → AI 调用日志」；AI 设置页补重试/熔断/SLA/日志保留天数与实时熔断状态，测试连接改为回显模型、耗时、HTTP 码与错误原因。
- 模块图标换为「豆包工作模式」公文包标识（512×512 圆角透明底）。
- 文档：技术文档新增第 10 章（调用链、重试与熔断、模板解析、工单侧能力、权限与定时任务、升级自检、边界）；使用指南 4.5 补参数表与 6 条排障项；用户指南第 7 节改为图文版（置信档、提示词模板、调用日志、AI 设置共 6 张截图）。

## 2026-12-13 · v1.1.0 扫码枪自动适配

- `mes_pipeline` 20.0.1.1.0：新增 `mes.scanner.profile`（条码清洗 / 自动提交 / 静默判定 / 防连击 / 按人分配），自带两条默认配置。
- 扫码框改为 OWL 字段组件 `mes_scanner`：焦点常驻、Enter 或静默判定自动提交、提交后不重开弹窗、声光反馈、`api_scan` 只刷新字段。
- 新增 `api_scan` 服务端入口（不抛异常，返回扁平结果字典），按钮 `action_scan` 复用同一逻辑。
- 自动匹配工序：按岗位范围内顺序最靠前的待过工序定位；错误提示区分「没找到订单 / 工序不归本岗位 / 岗位没绑工序」。
- 修复：安全 XML 不再在组上写 `user_ids`（升级会把操作工踢出组，扫码台报 Access Error）；组补 `implied_ids` 内含 `User`。
- 修复：`record.update` 逐字段写回，只读字段写失败时不再导致扫码框卡住。
- 文档：技术文档补 2.4.1 扫码枪实现要点、Owl 3 与权限组三条 Odoo 20 踩坑；使用指南补 4.4.1 扫码枪配置；用户指南第 6 节改为扫码枪实拍图文。

## 2026-12-13 · v1.0.0 开源首发

- 新增 `website_cn_icp` 20.0.1.0.0：网站页脚 ICP/公安备案号、网站配置内维护入口、备案台账关联。
- 新增文档：`docs/技术文档.md`、`docs/使用指南.md`、`docs/用户指南.md`，补齐 `filing_management_contract/project/asset`、`website_cn_icp` 的模块 README。
- 统一仓库许可证为 LGPL-3（`__manifest__.py` 的 `license` 同步为 `LGPL-3`）。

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
