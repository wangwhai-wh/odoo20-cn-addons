# -*- coding: utf-8 -*-
from odoo import api, fields, models


class MesWorkstation(models.Model):
    _inherit = 'mes.workstation'

    location_id = fields.Many2one(
        'stock.location', string='线边库位',
        domain=[('usage', '=', 'internal')],
        help='该工位的物料配送落点，配送单完成后物料即在此库位')
    default_source_location_id = fields.Many2one(
        'stock.location', string='默认领料库位',
        domain=[('usage', '=', 'internal')],
        help='生成配送单时默认的发料库位（如 来料仓/来料入库、半成品仓/半成品存放）')
    receiver_id = fields.Many2one('res.users', string='岗位签收人')

    def _cn_ensure_location(self):
        root = self.env.ref('cn_logistics.loc_line_root', raise_if_not_found=False)
        if not root:
            return
        Loc = self.env['stock.location'].with_context(active_test=False)
        for ws in self:
            if not ws.location_id:
                loc = Loc.search([('name', '=', ws.name), ('location_id', '=', root.id)], limit=1)
                if not loc:
                    loc = Loc.create({
                        'name': ws.name or ws.code or ('工位%s' % ws.id),
                        'location_id': root.id,
                        'usage': 'internal',
                        'company_id': root.company_id.id,
                    })
                ws.location_id = loc.id
            if not ws.default_source_location_id:
                rm = self.env.ref('cn_warehouse.loc_rm_stock', raise_if_not_found=False)
                if rm:
                    ws.default_source_location_id = rm.id

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._cn_ensure_location()
        return records

    def action_open_line_location(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': '线边库位',
            'res_model': 'stock.location',
            'res_id': self.location_id.id,
            'view_mode': 'form',
            'target': 'current',
        }
