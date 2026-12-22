# Odoo 20 中国本地化扩展集（odoo20-cn-addons）

面向中国中小制造/贸易企业的一套 Odoo 20 扩展模块，覆盖**备案合规、收款对账、中国会计、产线 MES、AI 运营中台、网站备案页脚、固定资产管理**七块业务，全部在 Odoo 20（`20.0+e-20261121`）实库安装、造数据、跑通业务闭环后开源。

- 仓库：<https://github.com/wangwhai-wh/odoo20-cn-addons>
- 镜像：<https://gitee.com/wangwhai/odoo20-cn-addons>
- 许可：LGPL-3，与 Odoo 社区生态一致，可商用、可二次开发
- 适用版本：Odoo 20.0（Python 3.12 / PostgreSQL 16）
- 界面语言：简体中文（模块内文案直接为中文，无需额外 po 文件）

## 模块清单

| 模块 | 版本 | 依赖 | 一句话说明 |
|---|---|---|---|
| `filing_management` | 20.0.1.0.0 | base, mail | 备案台账 + 两级审批 + 到期预警 + 备案登记表 PDF |
| `filing_management_contract` | 20.0.1.0.0 | filing_management, sale, purchase | 销售/采购订单上关联备案 |
| `filing_management_project` | 20.0.1.0.0 | filing_management, project | 项目卡上关联备案 |
| `account_asset` | 20.0.1.0.0 | account, mail | 企业版 `account_asset` 的社区平替：资产卡片、折旧计划、月度折旧凭证、中国凭证审核衔接 |
| `filing_management_asset` | 20.0.1.0.0 | filing_management, account_asset | 资产卡上关联备案 |
| `cn_payment_collection` | 20.0.1.5.0 | base, account, mail | 扫码收款、在线支付回调、收款自动记账、账单自动对账 |
| `l10n_cn_plus` | 20.0.1.0.5 | account, l10n_cn | 中国式记账凭证（三签）、中文账簿、资产负债表、利润表（现行口径 + 新列报准则五类·分析填列，行定义表 + 科目/凭证行归类可维护）、期末结转 |
| `mes_pipeline` | 20.0.1.1.0 | base, product, mail | 27 道工序扫码防错 + 扫码枪自动适配 + 工艺指南按岗位上发与阅读确认 |
| `doubao_ai_manager` | 20.0.1.1.0 | base, mail, account, sale, purchase, stock, stock_account | 销售/采购/库存三账自动对账 + 客户来信 AI 自动客服 + 调用日志/熔断/提示词模板 |
| `website_cn_icp` | 20.0.1.0.0 | website, filing_management | 网站页脚 ICP/公安备案号，网站配置内可维护 |

## 快速安装

```bash
# 1. 把仓库里的模块目录放进自定义 addons 目录
git clone https://github.com/wangwhai-wh/odoo20-cn-addons.git /opt/odoo-addons-src

# 2. odoo.conf 的 addons_path 追加该目录
#    addons_path = /usr/lib/python3/dist-packages/odoo/addons,/opt/odoo-addons-src

# 3. 按依赖顺序安装（示例库 cn_test）
python3 -m odoo -c /etc/odoo/odoo.conf -d cn_test \
  -i filing_management,filing_management_contract,filing_management_project,account_asset,l10n_cn_plus,filing_management_asset,cn_payment_collection,mes_pipeline,doubao_ai_manager,website_cn_icp \
  --stop-after-init

# 4. 升级某个模块
python3 -m odoo -c /etc/odoo/odoo.conf -d cn_test -u website_cn_icp --stop-after-init
```

> `filing_management_asset` 依赖 `account_asset`。本仓库自带社区平替 `account_asset`（LGPL-3），
> 社区版直接安装即可，不需要企业版授权；两者模块技术名一致，已装企业版的环境不会被覆盖。

## 文档索引

| 文档 | 面向 | 内容 |
|---|---|---|
| [docs/技术文档.md](docs/技术文档.md) | 开发/架构 | 模块依赖、数据模型、状态机、接口路由、权限模型、Odoo 20 兼容要点、固定资产模块实现（第 11 章）、测试方法 |
| [docs/使用指南.md](docs/使用指南.md) | 实施/运维 | 环境准备、备份、安装顺序、各模块初始化配置（含 4.7 固定资产）、定时任务、升级回滚、排错表 |
| [docs/用户指南.md](docs/用户指南.md) | 业务用户 | 按角色写的操作步骤：备案、收款、会计、固定资产折旧、生产、客服、网站 |
| [docs/account_asset-实施说明.md](docs/account_asset-实施说明.md) | 实施/开发 | 固定资产：折旧口径、中国凭证审核链路、演示数据口径、Odoo 20 定制库踩坑 |
| 各模块 `README.md` | 开发 | 该模块的功能细节、字段、分录规则、实现说明 |

三份主文档同时提供 A4 排版的 PDF（可直接打印或分发给客户）：
[docs/技术文档.pdf](docs/技术文档.pdf) ・ [docs/使用指南.pdf](docs/使用指南.pdf) ・ [docs/用户指南.pdf](docs/用户指南.pdf)
（PDF 与 md 是两份产物，md 改动后需重新导出 PDF。）

## 目录结构

```
odoo20-cn-addons/
├── filing_management/            # 备案台账主模块
├── filing_management_contract/   # 备案 × 销售/采购
├── filing_management_project/    # 备案 × 项目
├── filing_management_asset/      # 备案 × 资产
├── account_asset/                # 固定资产（企业版平替）
├── cn_payment_collection/        # 收款与对账
├── l10n_cn_plus/                 # 中国会计增强
├── mes_pipeline/                 # 产线 MES
├── doubao_ai_manager/            # 对账 + AI 客服
├── website_cn_icp/               # 网站备案页脚
└── docs/                         # 技术文档 / 使用指南 / 用户指南
```

## 已验证范围

在 Ubuntu + Odoo 20.0+e-20261121 + PostgreSQL 16 的库 `cn_test` 上完成：10 个模块安装/升级无报错；备案单从草稿走到已备案并出 PDF；收款单自动生成凭证并与发票核销、账单导入自动匹配；凭证三签、总账/明细账/资产负债表/利润表、期末结转出凭证；27 道工序扫码过站与防错拦截；对账批次生成差异明细；客服工单按知识库生成答复；网站页脚输出 ICP 与公安备案号并可点击跳转。

新列报准则利润表（`l10n_cn_plus` 20.0.1.0.4）在同一库实库验证：44 行行定义按财政部《一般企业利润表的列报格式和列报方法》逐行对齐，经营/投资/筹资三层出「经营利润 → 经营及投资利润 → 持续经营利润总额 → 持续经营净利润 → 净利润 → 综合收益总额」，本期净利润 145,000.00、本年累计 −803,597.22，与损益类科目原始发生额勾稽一致，未归类损益 0.00。

`l10n_cn_plus` 20.0.1.0.5 补验（2026-12-22，`odoo20` 库）：修「权益法其中项抢金额」（改 `cn_equity_method` 科目标志 + `EQUITY()` 公式）与「终止经营被资产处置收益抢走」（`match_priority`），并造 12 个损益科目 + 13 张 `DEMO-CAS30-*` 凭证覆盖五类：经营利润 182,000.00 → 经营及投资利润 318,000.00 → 持续经营利润总额 298,000.00 → 净利润 388,000.00，其他综合收益 7,000.00 → 综合收益总额 395,000.00，未归类 0.00；与损益类科目原始净额 395,000.00 完全勾稽。

`account_asset` 在定制库上的实施验证：4 个资产类别、12 张资产（原值合计 14,871,800.00）、1,200 期折旧计划，其中 224 期已计提并生成 224 张折旧凭证（累计折旧 2,670,363.99），与 `filing_management_asset` 的备案反查联动正常。

## 许可

LGPL-3（GNU Lesser General Public License v3），全文见 [LICENSE](LICENSE)。各模块 `__manifest__.py` 的 `license` 字段同为 `LGPL-3`。
