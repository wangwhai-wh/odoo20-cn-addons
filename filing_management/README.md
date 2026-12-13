# 备案管理（filing_management）

Odoo 20.0 自定义模块：通用备案台账 + 两级审批 + 有效期预警 + PDF 备案登记表。
另配三个桥接模块，把台账挂到合同、项目、资产上。

## 模块清单

| 模块 | 作用 | 依赖 |
|---|---|---|
| `filing_management` | 台账、类型、两级审批、到期预警、报表 | base、mail |
| `filing_management_contract` | 销售订单 / 采购订单上显示并关联备案 | sale、purchase |
| `filing_management_project` | 项目卡上显示并关联备案 | project |
| `filing_management_asset` | 资产卡上显示并关联备案 | account_asset |

桥接模块按需安装，不装也不影响台账本身。

## 安装

1. 确认模块目录已在 addons path 中。若未配置，在 `odoo.conf` 追加：

```
addons_path = <原有路径>,E:\BaiduNetdiskDownload\odoo20_enterprise_src_20261122_093124182838\odoo-20.0+e.20261121\custom_addons
```

2. 先装主模块，再按需装桥接模块（依赖会自动带出）：

```
python odoo-bin -c odoo.conf -d <测试库> -i filing_management --stop-after-init
python odoo-bin -c odoo.conf -d <测试库> -i filing_management_contract,filing_management_project,filing_management_asset --stop-after-init
```

注意两点：

- **Odoo 20 默认不装演示数据**。想要自带的三条示例备案，安装时加 `--with-demo`；否则用 `--without-demo`（或省略）。不想装演示数据时，建台账前先在「配置 → 备案类型」确认类型是否齐全。
- 如果源码包是 pip sdist（目录里没有 `odoo-bin` 脚本，只有 `odoo/` 包），改用 `python -m odoo` 起服务，参数完全一致。

3. 后续改代码用升级：

```
python odoo-bin -c odoo.conf -d <数据库名> -u filing_management --stop-after-init
```

4. 重启服务，左侧出现「备案管理」菜单（只有备案专员/主管可见）。

## 功能

- **备案台账**：编号按年自增（`BA/2026/0001`），含类型、外部备案号、备案机关、申报主体、统一社会信用代码、有效期、负责人、承办部门
- **两级审批**：草稿 → 提交初审 → 待终审 → 已备案；初审、终审分别记录审批人与日期，任一级可驳回并写入沟通记录；终审人不得与初审人相同，转已备案时校验有效期必填
- **状态流转**：已备案可发起变更（变更中）重新走审批，可注销、可失效后重新打开
- **有效期预警**：每日 cron 把过期备案置为已失效，并对临近到期的记录给负责人挂待办活动
- **变更留痕**：变更记录子表记录变更前/后内容，附件与沟通记录走 `mail.thread`
- **权限**：备案专员（台账读写、类型只读）/ 备案主管（维护类型、删除、终审）；终审按钮仅主管可见
- **多公司**：按 `company_id` 隔离
- **打印**：《备案登记表》PDF，含审批信息与签字栏
- **关联**：备案上可选销售订单、采购订单、项目、资产；对应的单据/项目/资产卡上会列出关联备案

## 实测记录（Odoo 20.0+e-20261106 / PostgreSQL 16）

在干净库上装过并逐项跑通，不是只做了静态检查：

| 项目 | 结果 |
|---|---|
| 四个模块安装 | 全部 `installed`，无加载报错 |
| 编号生成 | `BA/2026/0001` 起按年自增 |
| 两级审批 | 提交 → 初审 → 换人终审 → 已备案，审批人与日期正确留痕 |
| 同人终审 | 被拦住，提示「终审人不能与初审人相同」 |
| 缺有效期终审 | 被拦住，提示要求登记有效期 |
| 变更 → 重新审批 | 提交后初审/终审人自动清空，可重走流程 |
| 驳回 | 未填原因被拦住；填了原因回到草稿并写沟通记录 |
| 到期巡检 | cron 把过期记录置为已失效；临近到期 `expiry_state=expiring`、天数正确 |
| 视图 | form/list/kanban/search 四个视图 arch 均能正常后处理 |
| 报表 | 模板 HTML 渲染通过（含初审人、终审人两行）；PDF 需服务器装 `wkhtmltopdf` |
| 桥接 | 销售订单、采购订单、项目、资产表单都出现「关联备案」区块，反向关联可取到备案号 |
| 演示数据 | `--with-demo` 安装后 3 条备案 + 1 条变更记录按预期生成 |

## 预置备案类型

| 代码 | 名称 | 默认有效期 |
|---|---|---|
| WEB_ICP | 网站/域名 ICP 备案 | 3650 天 |
| PROJECT | 项目投资备案 | 730 天 |
| SEAL | 印章/证照备案 | 不强制（默认建议 365 天，可不填） |
| ASSET | 资产/设备备案 | 365 天 |

类型可在「备案管理 → 配置 → 备案类型」新增或调整，无需改代码。

## 二次扩展

- 加别的关联对象：照 `filing_management_project` 的样子做一个小模块，`filing.record` 加 Many2one、对方模型加 One2many，视图用 `//group[@name='filing_info']` 和 `//sheet` 两个锚点插入即可
- 需要对外查询：新增 portal 控制器与模板，`filing.record` 加 `access_token`
- 需要按类型定制字段：可为 `filing.category` 增加 `field_ids`，或在 `filing.record` 用 `properties` 字段替代固定字段
- 需要三级及以上审批：在 `state` 里继续加节点，审批人字段按级拆开，`action_approve` 里逐级校验

## 兼容性说明（Odoo 20）

本模块刻意避开了已废弃写法：

- 列表视图用 `<list>`，不用 `<tree>`
- 视图条件用 `invisible="state == 'x'"`，不用 `attrs`
- SQL 约束用 `models.Constraint`
- 权限组挂在 `res.groups.privilege` 上
- 访问控制与记录规则合并写在 `security/ir.access.csv`（含 `domain` 列），不再单独建 `ir.rule` 记录
- 定时任务不写 `numbercall` / `doall`
- 表单沟通区用 `<chatter/>`
- 报表动作没有 `report_file` 字段（20 已移除），文件名只写在 `print_report_name`
- `ir.actions.report._render_qweb_html(report_ref, docids)` 签名带 `report_ref`，不再是从记录上调
