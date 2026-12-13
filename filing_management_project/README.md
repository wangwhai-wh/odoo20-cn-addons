# 备案管理-项目关联（filing_management_project）

把备案台账挂到**项目**上，项目型业务（工程、系统集成、研发立项）可以在项目卡上直接看到相关备案状态。

## 功能

- `project.project` 表单新增「备案」页签，列出关联备案（编号、类型、外部备案号、状态、有效期、负责人）；
- `filing.record` 新增「项目」字段，一份备案可关联一个项目，项目侧汇总显示；
- 项目看板/列表可筛「有失效备案」的项目，便于交付前检查资质。

## 依赖

`filing_management`、`project`。仅字段与视图继承。

## 安装

```bash
sudo -u odoo python3 -m odoo -c /etc/odoo/odoo.conf -d <数据库> -i filing_management_project --stop-after-init
```

## 使用

1. 打开项目 → 「备案」页签 → 添加备案记录；
2. 或先在备案台账新建，选好「项目」；
3. 备案到期后，项目页签里该行状态会变「已失效」，由 cron 驱动，无需手工改。

## 注意

- 项目模块的「项目」表单在 Odoo 20 是 `project.edit_project`，若你的项目视图被自定义过，继承可能失效，按升级日志 XPath 提示调整。