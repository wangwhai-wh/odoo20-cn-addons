from odoo import api, fields, models


class FilingCategory(models.Model):
    _name = 'filing.category'
    _description = '备案类型'
    _order = 'sequence, name'

    name = fields.Char('类型名称', required=True, translate=True)
    code = fields.Char('类型代码', required=True, copy=False, help='唯一标识，用于报表筛选与外部系统对接')
    sequence = fields.Integer('排序', default=10)
    requires_expiry = fields.Boolean(
        '需登记有效期', default=True,
        help='勾选后，台账转为“已备案”时必须填写有效期至')
    default_validity_days = fields.Integer(
        '默认有效天数', default=365,
        help='新建备案时按备案完成日期自动推算有效期至')
    reminder_days = fields.Integer('提前预警天数', default=30)
    description = fields.Text('办理要点', help='如所需材料、办理机关、常见退回原因')
    active = fields.Boolean('启用', default=True)
    record_count = fields.Integer('备案数量', compute='_compute_record_count')

    _code_unique = models.Constraint('unique(code)', '备案类型代码必须唯一。')

    @api.depends('name')
    def _compute_record_count(self):
        data = self.env['filing.record']._read_group(
            [('category_id', 'in', self.ids)],
            ['category_id'],
            ['__count'],
        )
        counts = {category.id: count for category, count in data}
        for category in self:
            category.record_count = counts.get(category.id, 0)

    def action_open_records(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('filing_management.action_filing_record')
        action['domain'] = [('category_id', '=', self.id)]
        action['context'] = {'default_category_id': self.id}
        return action
