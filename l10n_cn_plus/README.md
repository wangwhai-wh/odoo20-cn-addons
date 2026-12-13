# 中国会计增强（l10n_cn_plus）

在 Odoo 20 社区/企业版会计基础上，把中国财务人员真正每天要用的东西补齐：
**记账凭证（三签流转）→ 账簿（总账/明细账/余额表/日记账）→ 报表（资产负债表/利润表）→ 期末结转与年结**。
底层科目、税率、增值税申报沿用官方 `l10n_cn`，本模块只做「中国习惯」的增强，不破坏官方模块。

## 一、安装

1. 模块目录：`custom_addons/l10n_cn_plus`，依赖 `account`、`l10n_cn`（安装本模块会自动装上 `l10n_cn`）。
2. 安装命令（服务器为例）：

```bash
python -m odoo -d <数据库> -i l10n_cn_plus --stop-after-init
```

3. 新库首次安装时，`post_init_hook` 会自动载入 **企业会计准则（cn_large_bis，197 个科目）** 科目表；
   已有科目表（如 `generic_coa`）的库不会被改动，可在「会计 → 中国会计 → 设置 → 载入中国科目表」手动切换（要求该公司没有任何凭证）。

## 二、功能一览

### 1. 记账凭证（account.move 增强）
| 字段 | 说明 |
| --- | --- |
| 凭证字 `cn_voucher_word` | 记 / 收 / 付 / 转，默认「记」 |
| 凭证号 `cn_voucher_no` | 同一公司、同一凭证字、同一年度内 `max+1` 自动连号；唯一性有约束 |
| 凭证字号 `cn_voucher_label` | 自动生成 `记-0001` 形式 |
| 附件张数 `cn_attachment_count` | 手工填写，打印时出现在右上角 |
| 制单人 / 审核人 / 记账人 | `cn_prepared_by`（默认当前用户）/ `cn_reviewed_by` / `cn_posted_by` |

流转规则：
- 制单 → **审核**（`action_cn_review`，制单人不能自审）→ **记账**（`action_post`）；
- 公司开关 `cn_require_voucher_review`（默认开）为真时，未审核的凭证点「记账」会直接报错；
- 期末结转等系统凭证用 `with_context(cn_skip_review=True)` 绕过审核，凭证字固定为「转」；
- 打印：`记账凭证（中国格式）` 报表（`account.move` 的打印菜单里可直接选），包含凭证字号、日期、摘要、会计科目、借贷金额、合计、**人民币大写**、附单据张数、制单/审核/记账/出纳签字栏。

### 2. 账簿（cn.report.wizard）
菜单「中国会计 → 账簿」，统一向导选期间后生成 PDF：

- **科目余额表**：期初借/贷、本期借/贷、本年累计借/贷、期末借/贷，含合计行；
- **总账**：按科目按月汇总（本月合计 + 余额）；
- **明细账**：逐笔（日期 / 凭证字号 / 摘要 / 借 / 贷 / 余额），含期初、本期合计、期末；
- **现金日记账 / 银行存款日记账**：按日记账类型（cash / bank）过滤的明细账。

### 3. 财务报表（cn.report.wizard）
- **资产负债表**：按财政部标准项目（货币资金、应收、存货、固定资产、应付、应交税费、实收资本、未分配利润…）映射科目代码前缀，输出「期末余额 / 年初余额」，带资产总计、负债和所有者权益总计（可核对平衡）；
- **利润表**：营业收入 → 营业成本 → 税金及附加 → 期间费用 → 其他收益/投资收益 → 营业利润 → 营业外收支 → 利润总额 → 所得税 → 净利润，输出「本期金额 / 本年累计」。

### 4. 期末处理（cn.period.close）
- **结转本期损益**：取期间内 `income / income_other / expense / expense_direct_cost / expense_depreciation` 类型的 posted 余额，逐科目对冲后差额进「本年利润」（4103，`equity_unaffected`）；
- **年末结转本年利润**：把 4103 余额转入「利润分配—未分配利润」（4104 下含「未分配利润」的科目）；
- 生成的都是「转」字凭证并自动记账，可在预览表格里先看清楚再生成。

## 三、与官方 l10n_cn 的关系

| 能力 | 来源 |
| --- | --- |
| 中国科目表（小企业 / 企业会计准则） | 官方 `l10n_cn`（本模块只做载入入口） |
| 增值税税率、税科目、增值税申报表 | 官方 `l10n_cn`（`account_tax_report_data.xml`，走 account_reports 引擎） |
| 英文版「Accounting Voucher」凭证打印 | 官方 `l10n_cn`（本模块新增中文凭证模板，不覆盖官方模板） |
| 记账凭证字号 / 三签 / 中文账簿 / 资产负债表 / 利润表 / 期末结转 | **本模块** |

## 四、实测验证记录（2026-11-29）

服务器 `192.168.10.129:8069`，库 `filing_test`（升级安装）与独立库 `cn_test`（全新安装）双库验证：

| 项目 | 结果 |
| --- | --- |
| 模块状态 | `l10n_cn_plus installed`，依赖 `l10n_cn installed`，无安装报错 |
| 菜单挂载 | 企业版自动挂到「Accounting」应用根下（`accountant.menu_accounting`）；`/web/webclient/load_menus` 返回 15 个中国会计菜单 |
| 科目表 | `filing_test` 由 `generic_coa`（50 科目）切到 `cn_large_bis`（262 科目含子级），zh_CN 语境下科目名为中文（库存现金 / 银行存款-人民币 / 主营业务收入 / 本年利润 …） |
| 凭证编号 | 新建凭证即得 `记-0001`，第二张 `记-0002`，跨年重新从 0001 起 |
| 三签控制 | 未审核的凭证点「记账」被拦（UserError）；制单人自审被拦；他人审核后可记账并记录记账人 |
| 凭证打印 | 中文 PDF 14.6 KB，金额大写正确（1000 → 壹仟元整） |
| 账簿 | 科目余额表 / 总账 / 明细账 / 现金日记账 / 银行存款日记账 均渲染成功 |
| 结转损益 | `转-0001`：6001 借 1000、6602 贷 300、4103 贷 700（收入冲借方、费用冲贷方） |
| 年结 | `转-0002`：4103 借 700 → 4104.99 贷 700 |
| 结转后报表 | 资产 700 = 负债+权益 700，完全平衡 |

切换科目表前的数据库备份：服务器 `~/filing_test_before_cn.dump`（`pg_restore` 可回滚）。

## 五、部署与维护

```bash
# 安装
python -m odoo -d <db> -i l10n_cn_plus --stop-after-init
# 升级（改了视图/模板/代码后）
python -m odoo -d <db> -u l10n_cn_plus --stop-after-init
# 重启
```

- 模块目录放 `--addons-path` 里的任意路径（本项目为 `custom_addons/l10n_cn_plus`）。
- 若把「中国会计」提升为独立一级应用（不挂在 Accounting 下），把 `views/cn_menus.xml` 里
  `menu_cn_root` 的 `parent` 去掉，并在 `security/cn_security.xml` 给该菜单加 `web_icon` 即可。
- 权限组「中国会计 / 会计」(`group_cn_accountant`) 已 implied 官方 `account.group_account_user`，
  需把使用人加入该组（admin 已加入）。

## 六、Odoo 20 兼容要点（二次开发避坑）

1. QWeb 已移除 `t-esc`，一律用 `t-out`；
2. `res.groups` 无 `category_id`，改用 `privilege_id`（`res.groups.privilege`）；
3. 模块分类用 `base.module_category_accounting`（没有 `..._accounting_finance`）；
4. `_render_qweb_html(report_ref, docids)` 第二个参数是位置参数；`_render_qweb_pdf(report_ref, res_ids=[...])`；
5. 模板里别写死 `with_context(lang='zh_CN')`，未装中文的库会报 `Invalid language code`；
6. XML 里用 `&#160;` 代替 `&nbsp;`；
7. 企业版的会计应用根菜单是 `accountant.menu_accounting`（显示名 Accounting），
   社区版才是 `account.menu_finance`（Invoicing）——本模块在两者之间自动适配。

## 七、已知限制 / 后续可做

- 现金流量表未实现（直接法需要按项目手工标注，或用间接法从资产负债表+利润表推导）；
- 资产负债表项目映射按 4 位科目代码前缀硬编码，若客户自建了非标准科目（如 1122 下再分层），需要相应扩展 `BS_ASSETS` 等映射表；
- 增值税申报依赖 `account_reports`（企业版），社区版只有 `account` 时该项不可用；
- 凭证号在跨年、跨公司时分别独立编号；中途手工改号可能触发唯一性校验报错，属预期行为。
