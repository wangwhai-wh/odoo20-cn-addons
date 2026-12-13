# 变更记录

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