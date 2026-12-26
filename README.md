# Odoo 20 中国本地化扩展集（odoo20-cn-addons）

面向中国中小制造/贸易企业的一套 Odoo 20 扩展模块，覆盖**备案合规、收款对账、中国会计（含往来账簿成套查询）、增值税申报、销售成本与毛利预警、业务单据-凭证核对、产线 MES、仓储与物流（三仓拆分 / 盘点与不良品管理、线边配送与成品发货）、AI 运营中台、网站运营（备案页脚 + SEO/AEO/GEO）、固定资产管理**业务，全部在 Odoo 20（`20.0+e-20261121`）实库安装、造数据、跑通业务闭环后开源。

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
| `l10n_cn_plus` | 20.0.1.0.5 | account, l10n_cn | 中国式记账凭证（三签）、中文账簿、试算平衡表、客商往来分类账、资产负债表、利润表（现行口径 + 新列报准则五类·分析填列，行定义表 + 科目/凭证行归类可维护）、期末结转 |
| `cn_vat_report` | 20.0.1.1.0 | account | 社区版增值税申报：主表 + 附表一（销售）+ 附表二（进项）+ 附表校验，行定义表与税种归类可维护，一般纳税人 / 小规模两套口径，不依赖企业版 `account_reports` |
| `mes_pipeline` | 20.0.1.1.0 | base, product, mail | 27 道工序扫码防错 + 扫码枪自动适配 + 工艺指南按岗位上发与阅读确认 |
| `cn_warehouse` | 20.0.1.0.0 | stock, mrp, mes_pipeline | 仓库按「来料仓 / 半成品仓 / 成品仓」拆分，存放库位中文名 + 17 个活跃作业类型，MES 完工入库自动落成品仓/成品存放 |
| `cn_warehouse_qc` | 20.0.1.0.0 | stock, cn_warehouse | 月 / 季 / 半年盘点与人工复核校验、不良品仓与退回供应商、残次品转库、报废审批与追踪报表 |
| `cn_logistics` | 20.0.1.0.1 | stock, mrp, sale_stock, cn_warehouse, mes_pipeline | 按生产计划 BOM 展开把物料配送到岗位线边库位（缺料拦截 + 退回线边）+ 成品发货登记与销售单据关联、发货留痕 |
| `doubao_ai_manager` | 20.0.1.1.0 | base, mail, account, sale, purchase, stock, stock_account | 销售/采购/库存三账自动对账 + 客户来信 AI 自动客服 + 调用日志/熔断/提示词模板 |
| `website_cn_icp` | 20.0.1.0.0 | website, filing_management | 网站页脚 ICP/公安备案号，网站配置内可维护 |
| `cn_website_seo` | 20.0.1.0.0 | website | 网站 SEO / AEO / GEO：关键词库与标题覆盖率、页面 100 分体检 + 全站批次、JSON-LD `@graph`、robots AI 爬虫策略、llms.txt、爬虫抓取日志（含 404 死链） |
| `cn_wechat_login` | 20.0.1.1.0 | base, web | 微信/企业微信扫码登录 + 账号绑定：绑定收进用户资料页签、已绑定/未绑定按钮同一位置、解绑后才可重绑、令牌一次性 |
| `sale_order_cost` | 20.0.1.0.0 | sale_management | 报价/下单环节成本与毛利测算：行成本、订单成本、毛利与毛利率三态（正常/低毛利/亏本），亏本订单普通人员不可确认、主管可放行 |
| `cn_account_reconcile` | 20.0.1.1.0 | account, stock, stock_account | 业务单据 ↔ 会计凭证成套核对：库存出入库单、收款单、折旧凭证与凭证金额核对，状态分一致/金额不符/仅草稿凭证/未出凭证，汇总与穿透跳转 |

## 快速安装

```bash
# 1. 把仓库里的模块目录放进自定义 addons 目录
git clone https://github.com/wangwhai-wh/odoo20-cn-addons.git /opt/odoo-addons-src

# 2. odoo.conf 的 addons_path 追加该目录
#    addons_path = /usr/lib/python3/dist-packages/odoo/addons,/opt/odoo-addons-src

# 3. 按依赖顺序安装（示例库 <your-db>）
python3 -m odoo -c /etc/odoo/odoo.conf -d <your-db> \
  -i filing_management,filing_management_contract,filing_management_project,account_asset,l10n_cn_plus,filing_management_asset,cn_payment_collection,cn_vat_report,mes_pipeline,cn_warehouse,cn_warehouse_qc,cn_logistics,doubao_ai_manager,website_cn_icp,cn_website_seo,cn_wechat_login,sale_order_cost,cn_account_reconcile \
  --stop-after-init

# 4. 升级某个模块
python3 -m odoo -c /etc/odoo/odoo.conf -d <your-db> -u website_cn_icp --stop-after-init
```

> `filing_management_asset` 依赖 `account_asset`。本仓库自带社区平替 `account_asset`（LGPL-3），
> 社区版直接安装即可，不需要企业版授权；两者模块技术名一致，已装企业版的环境不会被覆盖。
>
> `cn_vat_report` 同理：企业版的增值税申报挂在 `account_reports`（企业版专有）引擎上，社区版装不了；
> 本模块只用社区版 `account` 的税码、税额行和凭证数据自行取数，不引用企业版任何模块。安装后在
> 「会计 → 增值税申报」使用（含申报行定义、税种归类两个维护表）。

## 文档索引

| 文档 | 面向 | 内容 |
|---|---|---|
| [docs/技术文档.md](docs/技术文档.md) | 开发/架构 | 模块依赖、数据模型、状态机、接口路由、权限模型、Odoo 20 兼容要点、固定资产模块实现（第 11 章）、网站 SEO/AEO/GEO 实现（第 13 章）、测试方法 |
| [docs/使用指南.md](docs/使用指南.md) | 实施/运维 | 环境准备、备份、安装顺序、各模块初始化配置（含 4.7 固定资产）、定时任务、升级回滚、排错表 |
| [docs/用户指南.md](docs/用户指南.md) | 业务用户 | 按角色写的操作步骤：备案、收款、会计、固定资产折旧、生产、客服、网站 |
| [docs/account_asset-实施说明.md](docs/account_asset-实施说明.md) | 实施/开发 | 固定资产：折旧口径、中国凭证审核链路、演示数据口径、Odoo 20 定制库踩坑 |
| [docs/cn_logistics-实施说明.md](docs/cn_logistics-实施说明.md) | 实施/开发 | 线边配送与成品发货：模型与状态机、缺料/超发/退回闸门、22 项回归口径、上机步骤 |
| [docs/cn_website_seo-实施说明.md](docs/cn_website_seo-实施说明.md) | 实施/开发 | 网站 SEO/AEO/GEO：关键词与体检口径、JSON-LD / robots / llms.txt / sitemap 四项前台实测、8 条实现坑、实库验证 |
| [docs_cn_wechat_login_使用文档.md](docs/docs_cn_wechat_login_使用文档.md) | 实施/开发 | 扫码登录与账号绑定：配置、绑定/解绑/重绑全流程、路由与状态码、演示模式、测试项、踩坑 |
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
├── cn_vat_report/                # 增值税申报（社区版平替）
├── mes_pipeline/                 # 产线 MES
├── cn_warehouse/                 # 来料 / 半成品 / 成品三仓拆分
├── cn_warehouse_qc/              # 盘点复核与不良品管理
├── cn_logistics/                 # 线边配送与成品发货留痕
├── doubao_ai_manager/            # 对账 + AI 客服
├── website_cn_icp/               # 网站备案页脚
├── sale_order_cost/              # 销售订单成本与毛利预警
├── cn_account_reconcile/         # 业务单据-凭证核对
└── docs/                         # 技术文档 / 使用指南 / 用户指南
```

## 已验证范围

在 Ubuntu + Odoo 20.0+e-20261121 + PostgreSQL 16 的库 `<your-db>` 上完成：18 个模块安装/升级无报错；备案单从草稿走到已备案并出 PDF；收款单自动生成凭证并与发票核销、账单导入自动匹配；凭证三签、总账/明细账/资产负债表/利润表、期末结转出凭证；27 道工序扫码过站与防错拦截；对账批次生成差异明细；客服工单按知识库生成答复；网站页脚输出 ICP 与公安备案号并可点击跳转。

新列报准则利润表（`l10n_cn_plus` 20.0.1.0.4）在同一库实库验证：44 行行定义按财政部《一般企业利润表的列报格式和列报方法》逐行对齐，经营/投资/筹资三层出「经营利润 → 经营及投资利润 → 持续经营利润总额 → 持续经营净利润 → 净利润 → 综合收益总额」，本期净利润 145,000.00、本年累计 −803,597.22，与损益类科目原始发生额勾稽一致，未归类损益 0.00。

`l10n_cn_plus` 20.0.1.0.5 补验（2026-12-22，`<your-db>` 库）：修「权益法其中项抢金额」（改 `cn_equity_method` 科目标志 + `EQUITY()` 公式）与「终止经营被资产处置收益抢走」（`match_priority`），并造 12 个损益科目 + 13 张 `DEMO-CAS30-*` 凭证覆盖五类：经营利润 182,000.00 → 经营及投资利润 318,000.00 → 持续经营利润总额 298,000.00 → 净利润 388,000.00，其他综合收益 7,000.00 → 综合收益总额 395,000.00，未归类 0.00；与损益类科目原始净额 395,000.00 完全勾稽。

`account_asset` 在定制库上的实施验证：4 个资产类别、12 张资产（原值合计 14,871,800.00）、1,200 期折旧计划，其中 224 期已计提并生成 224 张折旧凭证（累计折旧 2,670,363.99），与 `filing_management_asset` 的备案反查联动正常。

`cn_vat_report` 20.0.1.1.0 实库验证（2026-12-22，`<your-db>` 库，期间 2026-12）：造 5 张销项（13% 100,000.00、9% 50,000.00、6% 10,000.00、3% 简易 20,000.00、免税 5,000.00）+ 2 张进项（13% 50,000.00、6% 8,000.00）共 7 张已过账发票，出表结果——销项税额 18,100.00、进项税额 6,980.00、应纳税额 11,120.00、简易计税 600.00、应纳税额合计 / 期末未缴 11,720.00；附表一按 13/9/6/3/免税分档 100,000/50,000/10,000/20,000/5,000，附表二按 13%/6% 分档 50,000/8,000；两条校验（附表一一般计税档税额合计 vs 主表第 11 行、附表二合计 vs 主表第 12 行）差异均为 0.00。留抵场景（上期留抵 20,000.00）：应抵扣合计 26,980.00、实际抵扣 18,100.00、应纳税额 0.00、期末留抵 8,880.00、应纳税额合计 600.00（仅简易部分）。

`cn_warehouse` 20.0.1.0.0 实库验证（2026-12-24，`<your-db>` 库）：来料仓（收货待检 → 来料入库，两步）、半成品仓、成品仓按存放库位拆分，库位改中文名并建 17 个活跃作业类型；`mes_pipeline` 升 20.0.3.1.0 后 MES 完工入库自动落「成品仓/成品存放」，BOM 倒扣改按来料仓取库位，产线完工 → 成品入库全程无人工选库位。

`cn_warehouse_qc` 20.0.1.0.0 实库验证（2026-12-24）：月盘 / 季盘 / 半年盘三类盘点单从草稿走到已过账，人工复核差异（盘盈 3 件、盘亏 2 件）逐条登记复核人与结论；不良品从待判定库位分流为退回供应商、残次品转库、报废待批 → 报废销毁，报废与退回均留申请单 + 审批痕迹，追踪报表按物料/库位/责任岗位出「产生 → 判定 → 处置」明细。

`cn_logistics` 20.0.1.0.1 实库验证（2026-12-24，22 项全链路回归全 PASS）：生产计划 FA-100 × 60 按 BOM 展开 120kg 单行，来料仓 180→60、岗位线边 +120，`LS00006`/`LSP00004` 完工签收；缺料 99,999kg 被拦截且不生成出库单；已送达不允许直接取消，须「退回线边」反向调拨（两库同时回冲）后再取消；成品发货必须挂销售订单并校验成品仓结存，超发 9,999 件被拒（不再出负库存）；重复配送/签收/发货均被拒；`SH00005` ↔ `S00005` 双向可查。演示视频《Odoo 20 物流管理：线边配送到岗+成品发货留痕》（76 秒）已发布抖音，配套实施说明见 [docs/cn_logistics-实施说明.md](docs/cn_logistics-实施说明.md)。

`sale_order_cost` 20.0.1.0.0 实库验证（2026-12-26）：行成本 = 数量 × 标准成本，订单成本含附加费用，毛利/毛利率按三态（正常/低毛利/亏本）判定；4 个单元测试 0 failed / 0 error（含无权限组亏本拦截、有权限组放行、阈值重算、除零保护）。

`cn_account_reconcile` 20.0.1.1.0 实库验证（2026-12-26）：156 行核对（一致 113 / 仅草稿 12 / 未出凭证 31 / 不符 0），单据合计 1,170,946.22、凭证合计 1,049,884.72、差异 121,061.50；未出凭证行源于上游库存计价凭证链路主数据（计价方法与存货/成本/差异科目映射）尚未配齐，属上游现状，非本模块缺陷。`l10n_cn_plus` 往来账簿补验：试算平衡期初 4,121,766.77、本期 6,510,422.28、期末 10,499,289.05，差额全 0、平衡；客商往来 2 户 44 笔合计 506,825.06。

## 许可

LGPL-3（GNU Lesser General Public License v3），全文见 [LICENSE](LICENSE)。各模块 `__manifest__.py` 的 `license` 字段同为 `LGPL-3`。
