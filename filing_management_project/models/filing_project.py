from odoo import fields, models


class FilingRecord(models.Model):
    _inherit = 'filing.record'

    project_id = fields.Many2one(
        'project.project', string='关联项目', index=True, copy=False)


class ProjectProject(models.Model):
    _inherit = 'project.project'

    filing_record_ids = fields.One2many(
        'filing.record', 'project_id', string='关联备案', copy=False)
