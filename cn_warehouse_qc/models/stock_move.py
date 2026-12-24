# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError

SCRAP_REASON = [
    ('defective', '残次报废'),
    ('expired', '过期报废'),
    ('damaged', '损坏报废'),
    ('process', '工艺/加工报废'),
    ('count', '盘亏转报废'),
    ('other', '其他'),
]


class StockMove(models.Model):
    _inherit = 'stock.move'

    cn_scrap_reason = fields.Selection(SCRAP_REASON, string='报废原因分类', copy=False)
    cn_scrap_note = fields.Char('报废情况说明', copy=False)
    cn_scrap_approved = fields.Boolean('报废已审批', copy=False)
    cn_scrap_approver_id = fields.Many2one('res.users', string='报废审批人', copy=False)
    cn_scrap_approved_date = fields.Datetime('审批时间', copy=False)
    cn_scrap_cost = fields.Float('报废成本', compute='_compute_cn_scrap_cost', store=True,
                                 digits='Product Price')
    cn_scrap_ref = fields.Char('报废单号', compute='_compute_cn_scrap_ref')

    @api.depends('reference', 'product_id', 'is_scrap')
    def _compute_cn_scrap_ref(self):
        for move in self:
            if not move.is_scrap:
                move.cn_scrap_ref = move.reference or ''
            else:
                move.cn_scrap_ref = move.reference or ('SCRAP/%05d' % (move.id or 0))

    @api.depends('quantity', 'product_id', 'is_scrap')
    def _compute_cn_scrap_cost(self):
        for move in self:
            price = move.product_id.standard_price or 0.0
            move.cn_scrap_cost = (move.quantity or 0.0) * price if move.is_scrap else 0.0

    def action_cn_scrap_approve(self):
        for move in self:
            if not move.is_scrap:
                raise UserError('只有报废单可以审批，当前单据不是报废移动。')
            if move.state == 'done':
                raise UserError('报废单 %s 已完成，不能再审批。' % move.reference)
            if not move.cn_scrap_reason:
                raise UserError('请先选择报废原因分类再审批。')
            move.write({
                'cn_scrap_approved': True,
                'cn_scrap_approver_id': self.env.user.id,
                'cn_scrap_approved_date': fields.Datetime.now(),
            })
        return True

    def action_cn_scrap_done(self):
        """一键确认并完工（Odoo 20 需 picked=True 才会真正扣减）。"""
        for move in self:
            if not move.is_scrap:
                raise UserError('只有报废单可以执行完工。')
        self._action_confirm(merge=False)
        self._action_assign()
        for move in self:
            if move.move_line_ids:
                move.move_line_ids.write({'quantity': move.product_uom_qty, 'picked': True})
            else:
                self.env['stock.move.line'].create({
                    'move_id': move.id,
                    'product_id': move.product_id.id,
                    'location_id': move.location_id.id,
                    'location_dest_id': move.location_dest_id.id,
                    'quantity': move.product_uom_qty,
                    'picked': True,
                    'company_id': move.company_id.id,
                })
            move.picked = True
        self._action_done()
        return True

    def _action_done(self, *args, **kwargs):
        # 报废必须“原因分类 + 审批”双齐，才允许扣减库存
        for move in self:
            if not move.is_scrap:
                continue
            if not move.cn_scrap_reason:
                raise UserError('报废单必须填写「报废原因分类」后才能完成：%s'
                                % (move.reference or move.product_id.display_name))
            if not move.cn_scrap_approved:
                raise UserError('报废单尚未审批，不能扣减库存：%s（原因 %s）。'
                                '请先在报废单上点「审批」。'
                                % (move.reference or move.product_id.display_name,
                                   dict(SCRAP_REASON).get(move.cn_scrap_reason)))
        return super()._action_done(*args, **kwargs)
