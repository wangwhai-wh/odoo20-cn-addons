# 变更记录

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