# cn_logistics（物流管理）实施说明 — 20.0.1.0.1

面向离散制造车间的**线边物料配送 + 成品发货留痕**模块。依赖 `stock` / `mrp` / `sale_stock` / `cn_warehouse` / `mes_pipeline`。

## 一、业务口径

| 需求 | 落点 |
| --- | --- |
| 物流从生产计划表配送物料到岗位 | `cn.line.supply`：选 MES 生产计划 + 配送工位 → 「按BOM生成需求」展开 → 「执行配送」从发料库位调到工位线边库位 → 岗位签收 |
| 发货出库记录留痕 | `cn.shipment`：承运商、运单号、车牌、司机、电话、件数、毛重、发货时间、签收人/电话/时间/结果，全程 chatter |
| 成品发货对应销售单据 | 发货单必须挂 `sale.order`，出库单优先复用 `sale_stock` 的 `FG/OUT` 拣货单，源库位＝成品仓/成品存放 |

## 二、模型与状态机

### 1. 工位扩展 `mes.workstation`

| 字段 | 说明 |
| --- | --- |
| `location_id` | 工位线边库位（线边仓/岗位XX-工序） |
| `default_source_location_id` | 默认领料库位，默认 `cn_warehouse.loc_rm_stock`（来料仓/来料入库） |
| `receiver_id` | 岗位签收人 |

安装钩子为 27 个工位各建一个线边库位；新建工位自动补建。

### 2. 配送单 `cn.line.supply` / 明细 `cn.line.supply.line`

- 单号 `LS` + 5 位；字段含生产计划、配送工位、对应工序、发料库位、线边库位、配送人、岗位签收人、计划配送日、实际送达时间、岗位签收时间、配送出库单、需求合计 / 实发合计。
- 明细：物料、单位、需求数量、实发数量、发料库位现有量、备注。
- 状态机：`草稿 → 已送达 → 已签收`，另有 `已退回线边`、`取消`。

动作：

1. **按BOM生成需求**：取成品 `mrp.bom`（`product_tmpl_id` 回退 `product_id`），按 `工单数量 ÷ BOM 产出` 展开，`bom.line.uom_id` 与物料单位不同时换算。
2. **执行配送**：先缺料拦截（发料库位 `stock.quant` 实存校验，不足抛「需 X，现有 Y」）；通过后建 `internal` 拣货单（作业类型「线边配送」，序列 `LSP`），确认预占 → `quantity + picked=True` → 完工，发料库位减、线边库位增。
3. **岗位签收**：登记签收时间，转「已签收」；重复签收被拒。
4. **退回线边**：从线边库位反向调拨回发料库位，建反向内部拣货单（同 `LSP` 序列）并完工，两库同时回冲，转「已退回线边」；退回后才允许取消或重置草稿。

### 3. 发货登记 `cn.shipment`

- 关联：销售订单（必填）、收货客户（`partner_shipping_id`）、发货仓库（默认 FG）、发货出库单。
- 物流：承运商、运单号、车牌号、司机、司机电话、件数、毛重。签收：签收人、电话、时间、结果（正常/部分/拒收）、说明。
- 状态机：`草稿 → 已发货 → 已签收`，可取消。
- 动作：生成/关联出库单（优先复用未完成的 `outgoing` 拣货单，无则按 FG 发货类型建单，行带 `sale_line_id`）；确认发货（先做成品仓结存校验，再完工出库并登记时间/承运商/运单）；登记签收。

## 三、内控闸门（20.0.1.0.1）

| 缺陷 | 修复 |
| --- | --- |
| 已送达直接取消 → 账实不符 | 取消对 `delivered` / `received` 报错；新增「退回线边」反向调拨 |
| 超发静默出负库存 | `action_ship` 前 `_cn_check_fg_stock`：不足报「成品库存不足，不能发货：需 X，现有 Y」 |
| 重复配送 / 签收 / 发货 | 动作前统一校验状态，非预期状态抛 `UserError` |

## 四、全流程回归（22 项，实库 `odoo20`，全部 PASS）

1. 计划 MO2026120013（FA-100 × 60）按 BOM 展开：1 件耗铝棒 2kg → 120kg 单行
2. 来料仓 180 → 60；3. 岗位线边 +120；4. `LS00006` / `LSP00004` 已送达且完工
5. 重复配送被拒；6. 签收成功；7. 重复签收被拒；8. 已签收不能取消
9. 第二单 20kg 到线边；10. 已送达直接取消被拒；11. 退回线边双库回冲；12. 退回后可取消
13. 缺料 99,999kg 拦截；14. 拦截后不生成出库单
15. 成品超发 9,999 件拦截；16. 拦截后发货单仍草稿、出库单未完工；17. 复用销售订单 `FG/OUT`
18. 发货后成品仓 29 → 23；19. 重复发货被拒；20. 客户签收留痕；21. 已签收不能取消；22. `SH00005` ↔ `S00005` 双向可查

保留数据：配送单 `LS00003`（岗位11 半成品 30 件）、`LS00004`（缺料拦截已取消）、`LS00005`（岗位02 铝棒 60kg）、`LS00006`（岗位03 铝棒 120kg）、`LS00007`（退回线边后取消）；发货单 `SH00001` / `SH00002` / `SH00003` / `SH00005` 全部已签收。结存：来料仓铝棒 60kg、成品仓 FA-100 23 件、线边仓合计 180。

## 五、上机步骤

```bash
sudo -u odoo /opt/odoo20/venv/bin/python /opt/odoo20/server/odoo-bin \
  -c /opt/odoo20/config/odoo.conf -d odoo20 -i cn_logistics --stop-after-init
# 升级
sudo -u odoo /opt/odoo20/venv/bin/python /opt/odoo20/server/odoo-bin \
  -c /opt/odoo20/config/odoo.conf -d odoo20 -u cn_logistics --stop-after-init
```

安装钩子幂等完成：线边仓根库位（`view`）→ 27 个工位线边库位 → 「线边配送」作业类型（`internal`，源库位默认来料仓/来料入库）→ 序列 `LSP` / `LS` / `SH`。

菜单：**库存 → 物流管理**（线边物料配送 / 成品发货登记 / 工位线边库位）。三个视图均带列表、表单、透视与图表，可按工位、状态、生产计划、客户、承运商、发货月分组。

## 六、Odoo 20 适配要点

- `mrp.bom.line` 只有 `uom_id`，无 `product_uom_id`。
- 新建拣货单不自动取号，需 `picking_type.sequence_id.next_by_id()`。
- 完工必须 `move.quantity` + `move.picked = True`（含 `move.line` 层），否则不扣库存。
- 搜索视图分组过滤器不能包 `<group expand="1">`，必须放顶层。
- `stock.picking` 已无 `warehouse_id`，仓库从 `picking_type_id.warehouse_id` 取。
- ACL 用 `ir.access` 新表，CSV 的 `model_id` 直接写模型名、`operation` 用 `crud`。
- 无 `stock.scrap` / `stock.return.picking`，退回与报废均自建调拨。

## 七、许可

LGPL-3，与 `odoo20-cn-addons` 其他模块一致。
