from odoo import api, fields, models


class FilingChange(models.Model):
    _name = 'filing.change'
    _description = '备案变更记录'
    _order = 'change_date desc, id desc'

    record_id = fields.Many2one(
        'filing.record', string='备案', required=True,
        ondelete='cascade', index=True)
    change_date = fields.Date(
        '变更日期', required=True, default=fields.Date.context_today)
    change_type = fields.Selection([
        ('modify', '信息变更'),
        ('renew', '续期'),
        ('correct', '补正'),
        ('cancel', '注销'),
    ], string='变更类型', required=True, default='modify')
    before_text = fields.Text('变更前')
    after_text = fields.Text('变更后')
    note = fields.Char('说明')
    user_id = fields.Many2one(
        'res.users', string='经办人', default=lambda self: self.env.user)
    company_id = fields.Many2one(
        'res.company', string='公司', related='record_id.company_id',
        store=True, index=True)
