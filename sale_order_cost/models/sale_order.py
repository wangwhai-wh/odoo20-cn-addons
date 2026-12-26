# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    extra_cost_amount = fields.Monetary(
        string='附加费用', compute='_compute_cost_summary', store=True,
        currency_field='currency_id', help='按订单不含税销售额与附加费用率计提的运费、包装等费用。')
    cost_total = fields.Monetary(
        string='预计成本总额', compute='_compute_cost_summary', store=True,
        currency_field='currency_id')
    margin_total = fields.Monetary(
        string='预计毛利', compute='_compute_cost_summary', store=True,
        currency_field='currency_id')
    margin_rate = fields.Float(
        string='毛利率(%)', compute='_compute_cost_summary', store=True, digits=(5, 2))
    cost_status = fields.Selection(
        selection=[('normal', '正常'), ('low_margin', '低毛利'), ('loss', '亏本')],
        string='成本状态', compute='_compute_cost_summary', store=True, default='normal')

    @api.depends('order_line.line_cost', 'amount_untaxed',
                 'company_id.extra_cost_rate', 'company_id.min_margin_rate')
    def _compute_cost_summary(self):
        for order in self:
            extra_rate = order.company_id.extra_cost_rate or 0.0
            extra_cost = order.amount_untaxed * extra_rate / 100.0
            line_cost_total = sum(order.order_line.mapped('line_cost'))
            cost_total = line_cost_total + extra_cost
            margin = order.amount_untaxed - cost_total
            margin_rate = (
                margin / order.amount_untaxed * 100.0 if order.amount_untaxed else 0.0
            )

            order.extra_cost_amount = extra_cost
            order.cost_total = cost_total
            order.margin_total = margin
            order.margin_rate = margin_rate

            if margin < 0:
                order.cost_status = 'loss'
            elif margin_rate < (order.company_id.min_margin_rate or 0.0):
                order.cost_status = 'low_margin'
            else:
                order.cost_status = 'normal'

    def _check_loss_block(self):
        """亏本订单拦截：无权限组的普通销售不能确认。"""
        self.ensure_one()
        if self.cost_status == 'loss' and self.company_id.block_on_loss:
            if not self.env.user.has_group('sale_order_cost.group_ignore_loss'):
                raise UserError(_(
                    '订单「%s」预计亏本（毛利 %s，毛利率 %.2f%%），不能确认。'
                    '请核对产品单位成本与附加费用，或联系拥有放行权限的销售主管处理。'
                ) % (self.name, self.margin_total, self.margin_rate))

    def action_confirm(self):
        for order in self:
            order._check_loss_block()
        return super().action_confirm()
