# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.exceptions import UserError


class CnChartLoad(models.TransientModel):
    _name = 'cn.chart.load'
    _description = '载入中国科目表'

    template = fields.Selection(
        [('cn_large_bis', '企业会计准则（197 个科目，推荐）'),
         ('cn', '小企业会计准则（90 个科目）')],
        string='会计准则', default='cn_large_bis', required=True,
    )

    def action_load(self):
        self.ensure_one()
        company = self.env.company
        if self.env['account.move'].search_count([('company_id', '=', company.id)]):
            raise UserError('本公司已有凭证数据，不能重新载入科目表。\n如需切换请先清空会计数据或新建公司账套。')
        try:
            self.env['account.chart.template'].try_loading(
                self.template, company=company, install_demo=False)
        except Exception as exc:  # noqa: BLE001
            raise UserError('载入失败：%s' % exc) from exc
        return {'type': 'ir.actions.act_window_close'}
