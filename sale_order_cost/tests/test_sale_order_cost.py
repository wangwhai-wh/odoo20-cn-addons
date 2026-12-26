# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestSaleOrderCost(TransactionCase):

    def setUp(self):
        super().setUp()
        self.partner = self.env['res.partner'].create({'name': 'Test Partner'})
        self.product = self.env['product.product'].create({
            'name': 'Test Product',
            'standard_price': 80.0,
            'list_price': 100.0,
        })

    def _make_order(self, qty, price_unit, unit_cost=None):
        return self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'product_uom_qty': qty,
                'price_unit': price_unit,
                'unit_cost': unit_cost if unit_cost is not None else self.product.standard_price,
            })],
        })

    def test_cost_and_margin_normal(self):
        # 收入 1000，成本 800，毛利 200，毛利率 20%（默认阈值 10%）
        order = self._make_order(10, 100.0)
        self.assertAlmostEqual(order.cost_total, 800.0)
        self.assertAlmostEqual(order.margin_total, 200.0)
        self.assertEqual(order.cost_status, 'normal')

    def test_low_margin(self):
        self.env.company.min_margin_rate = 30.0
        order = self._make_order(10, 100.0)  # 毛利率 20% < 30%
        self.assertEqual(order.cost_status, 'low_margin')

    def test_loss_blocked_without_group(self):
        order = self._make_order(10, 80.0, unit_cost=90.0)  # 收入 800，成本 900
        self.assertEqual(order.cost_status, 'loss')
        with self.assertRaises(UserError):
            order.action_confirm()

    def test_loss_allowed_with_group(self):
        group = self.env.ref('sale_order_cost.group_ignore_loss')
        self.env.user.group_ids = [(4, group.id)]
        order = self._make_order(10, 80.0, unit_cost=90.0)
        order.action_confirm()
        self.assertEqual(order.state, 'sale')
