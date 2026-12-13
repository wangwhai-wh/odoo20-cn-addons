# 备案管理-合同关联（filing_management_contract）

把备案台账挂到**销售订单**与**采购订单**上，接线员/销售在业务单据上就能看到这张单涉及的备案是否齐备。

## 功能

- `sale.order`、`purchase.order` 表单新增「备案」页签，列出关联的备案记录（编号、类型、外部备案号、状态、有效期）；
- `filing.record` 上新增「销售订单」「采购订单」两个关联字段，同一张备案可挂到多张单据；
- 备案列表/看板可按订单筛选，反向追溯「这批货对应的资质有没有过期」。

## 依赖

`filing_management`、`sale`、`purchase`。只做字段与视图继承，不新增数据表。

## 安装

```bash
sudo -u odoo python3 -m odoo -c /etc/odoo/odoo.conf -d <数据库> -i filing_management_contract --stop-after-init
```

## 使用

1. 销售订单/采购订单打开后进「备案」页签，点「添加」选择已有备案，或在备案台账里选订单；
2. 备案状态为「已失效」时，列表有醒目标记，便于发货前复核；
3. 不装本模块，备案台账与审批照常可用。

## 注意

- 需要先装 `filing_management`；
- Odoo 20 中订单页签的视图 id 为 `sale.view_order_form`、`purchase.purchase_order_form`，若上游模块改版导致继承失败，升级日志会给出 XPath 报错，按提示调整锚点即可。