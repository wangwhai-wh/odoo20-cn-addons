# -*- coding: utf-8 -*-
from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    def _cn_reparent_menus(self):
        """把「中国会计」挂到企业版的 Accounting 一级应用下（社区版无该菜单时保持原父级）。"""
        root = self.env.ref('l10n_cn_plus.menu_cn_root', raise_if_not_found=False)
        target = self.env.ref('accountant.menu_accounting', raise_if_not_found=False)
        if root and target and root.parent_id != target:
            root.write({'parent_id': target.id})
        return True
