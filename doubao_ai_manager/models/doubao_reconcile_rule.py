# -*- coding: utf-8 -*-
import logging
from datetime import datetime, time, timedelta

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)


class DoubaoReconcileRule(models.Model):
    _name = 'doubao.reconcile.rule'
    _description = '自动对账规则'
    _order = 'sequence, id'

    name = fields.Char('规则名称', required=True)
    code = fields.Selection([
        ('sale_invoice', '销售订单 ↔ 已开票'),
        ('sale_payment', '销售发票 ↔ 已收款'),
        ('purchase_bill', '采购订单 ↔ 收货 ↔ 应付'),
        ('stock_ledger', '库存估值 ↔ 存货总账'),
    ], string='对账类型', required=True, default='sale_invoice')
    sequence = fields.Integer('排序', default=10)
    active = fields.Boolean('启用', default=True)
    company_id = fields.Many2one('res.company', '公司', default=lambda self: self.env.company)
    tolerance = fields.Float('金额容差', default=1.0, digits=(16, 2),
                             help='差异绝对值超过该金额才生成差异行')
    qty_tolerance = fields.Float('数量容差', default=0.01, digits='Product Unit',
                                 help='数量差异超过该值才生成差异行')
    days_window = fields.Integer('时间窗口（天）', default=7,
                                 help='超过多少天未开票/未收款/未开票收货才算异常')
    auto_run = fields.Boolean('每日自动执行', default=True)
    last_run_date = fields.Datetime('上次执行时间', readonly=True, copy=False)
    note = fields.Text('说明')

    _code_unique = models.Constraint(
        'unique(code, company_id)',
        '同一公司下同一种对账类型只能有一条规则。',
    )

    # ------------------------------------------------------------------
    # 对外入口
    # ------------------------------------------------------------------
    @api.model
    def cron_run_daily(self):
        """每日定时对账：昨天作为期末，自动生成批次并执行。"""
        today = fields.Date.context_today(self)
        date_to = today - timedelta(days=1)
        rules = self.search([('auto_run', '=', True), ('active', '=', True)])
        for rule in rules:
            try:
                rule.create_and_run(date_to=date_to)
            except Exception:  # noqa: BLE001
                _logger.exception('豆包AI：规则 %s 自动对账失败', rule.name)

    def create_and_run(self, date_from=None, date_to=None):
        self.ensure_one()
        date_to = date_to or fields.Date.context_today(self)
        date_from = date_from or (date_to - timedelta(days=max(self.days_window, 30)))
        run = self.env['doubao.reconcile.run'].create({
            'rule_id': self.id,
            'date_from': date_from,
            'date_to': date_to,
        })
        run.action_run()
        return run

    def action_run_now(self):
        self.ensure_one()
        run = self.create_and_run()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'doubao.reconcile.run',
            'res_id': run.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def _run(self, run):
        """执行规则，返回 (issues, checked_count)。"""
        self.ensure_one()
        checker = getattr(self, '_check_%s' % self.code, None)
        if not checker:
            return [], 0
        return checker(run)

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------
    def _issue(self, **kwargs):
        vals = {
            'issue_type': 'other',
            'severity': 'warning',
            'res_model': False,
            'res_id': 0,
            'reference': False,
            'partner_id': False,
            'amount_expected': 0.0,
            'amount_actual': 0.0,
            'diff_amount': 0.0,
            'qty_expected': 0.0,
            'qty_actual': 0.0,
            'message': False,
            'suggestion': False,
        }
        vals.update(kwargs)
        return vals

    def _company(self):
        return self.company_id or self.env.company

    def _to_company_amount(self, amount, currency, date):
        company = self._company()
        if not currency or currency == company.currency_id:
            return amount
        try:
            return currency._convert(amount, company.currency_id, company, date)
        except Exception:  # noqa: BLE001
            return amount

    def _period_domain(self, field_name, date_from, date_to):
        return [
            (field_name, '>=', datetime.combine(date_from, time.min)),
            (field_name, '<=', datetime.combine(date_to, time.max)),
        ]

    # ------------------------------------------------------------------
    # 1) 销售订单 ↔ 已开票
    # ------------------------------------------------------------------
    def _check_sale_invoice(self, run):
        company = self._company()
        tol = self.tolerance or 0.0
        win = self.days_window or 0
        domain = [('state', '=', 'sale'), ('company_id', '=', company.id)]
        domain += self._period_domain('date_order', run.date_from, run.date_to)
        orders = self.env['sale.order'].search(domain)
        issues = []
        for order in orders:
            invoices = order.invoice_ids.filtered(
                lambda m: m.state == 'posted' and m.move_type in ('out_invoice', 'out_refund'))
            expected = self._to_company_amount(
                order.amount_total, order.currency_id,
                order.date_order.date() if order.date_order else run.date_to)
            age = (run.date_to - order.date_order.date()).days if order.date_order else 0

            # 一张发票都没开：按「逾期未开票」处理，而不是金额差异
            if not invoices:
                if order.invoice_status == 'to invoice' and age >= win:
                    issues.append(self._issue(
                        issue_type='to_invoice', severity='warning',
                        res_model='sale.order', res_id=order.id,
                        reference=order.name, partner_id=order.partner_id.id,
                        amount_expected=expected, amount_actual=0.0, diff_amount=expected,
                        message='订单确认已 %s 天，仍未开票' % age,
                        suggestion='确认开票计划；若客户已取消，请及时作废订单',
                    ))
                continue

            invoiced = sum(invoices.mapped('amount_total_signed'))
            diff = expected - invoiced
            if abs(diff) > tol:
                issues.append(self._issue(
                    issue_type='invoice_diff',
                    severity='critical' if abs(diff) > max(tol * 5, 100) else 'warning',
                    res_model='sale.order', res_id=order.id,
                    reference=order.name, partner_id=order.partner_id.id,
                    amount_expected=expected, amount_actual=invoiced, diff_amount=diff,
                    message='订单金额与已开票金额不一致，已开票 %.2f' % invoiced,
                    suggestion='核对是否漏开票、重复开票或存在未核销的红字发票',
                ))
        return issues, len(orders)

    # ------------------------------------------------------------------
    # 2) 销售发票 ↔ 已收款
    # ------------------------------------------------------------------
    def _check_sale_payment(self, run):
        company = self._company()
        win = self.days_window or 0
        limit = run.date_to - timedelta(days=win)
        domain = [
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
            ('company_id', '=', company.id),
            ('payment_state', 'in', ('not_paid', 'partial', 'in_payment')),
            ('invoice_date_due', '!=', False),
            ('invoice_date_due', '<=', limit),
        ]
        invoices = self.env['account.move'].search(domain)
        issues = []
        for inv in invoices:
            residual = inv.amount_residual_signed
            total = inv.amount_total_signed
            overdue = (run.date_to - inv.invoice_date_due).days
            if inv.payment_state == 'in_payment':
                issue_type = 'payment_unmatched'
                message = '已有收款但未完成核销，逾期 %s 天' % overdue
                suggestion = '检查银行对账与收款单核销状态'
            else:
                issue_type = 'overdue_receivable'
                message = '应收账款逾期 %s 天，未收金额 %.2f' % (overdue, residual)
                suggestion = '跟进催收，或核对客户付款是否未登记'
            issues.append(self._issue(
                issue_type=issue_type,
                severity='critical' if overdue > max(win * 2, 30) else 'warning',
                res_model='account.move', res_id=inv.id,
                reference=inv.name, partner_id=inv.partner_id.id,
                amount_expected=total, amount_actual=total - residual, diff_amount=residual,
                message=message, suggestion=suggestion,
            ))
        return issues, len(invoices)

    # ------------------------------------------------------------------
    # 3) 采购订单 ↔ 收货 ↔ 应付
    # ------------------------------------------------------------------
    def _check_purchase_bill(self, run):
        company = self._company()
        win = self.days_window or 0
        qty_tol = self.qty_tolerance or 0.0
        domain = [('state', 'in', ('purchase', 'done')), ('company_id', '=', company.id)]
        domain += self._period_domain('date_order', run.date_from, run.date_to)
        orders = self.env['purchase.order'].search(domain)
        issues = []
        for po in orders:
            age = (run.date_to - po.date_order.date()).days if po.date_order else 0
            if po.receipt_status in ('full', 'partial') and po.invoice_status == 'to invoice' and age >= win:
                issues.append(self._issue(
                    issue_type='goods_no_bill', severity='warning',
                    res_model='purchase.order', res_id=po.id,
                    reference=po.name, partner_id=po.partner_id.id,
                    amount_expected=po.amount_total, amount_actual=0.0, diff_amount=po.amount_total,
                    message='已收货 %s 天但未收到供应商账单' % age,
                    suggestion='向供应商催票，避免本期成本跨期',
                ))
            elif po.invoice_status == 'invoiced' and po.receipt_status in ('pending', 'partial'):
                issues.append(self._issue(
                    issue_type='bill_no_goods', severity='critical',
                    res_model='purchase.order', res_id=po.id,
                    reference=po.name, partner_id=po.partner_id.id,
                    amount_expected=po.amount_total, amount_actual=0.0, diff_amount=po.amount_total,
                    message='账单已到但货物未全部入库（%s）' % po.receipt_status,
                    suggestion='核对在途货物与验收单，必要时冲回已入账成本',
                ))
            for line in po.order_line:
                if not line.product_id:
                    continue
                received = line.qty_received or 0.0
                invoiced = line.qty_invoiced if 'qty_invoiced' in line._fields else 0.0
                if abs(received - invoiced) <= qty_tol:
                    continue
                issues.append(self._issue(
                    issue_type='qty_diff', severity='warning',
                    res_model='purchase.order', res_id=po.id,
                    reference='%s / %s' % (po.name, line.product_id.display_name),
                    partner_id=po.partner_id.id,
                    qty_expected=received, qty_actual=invoiced,
                    diff_amount=abs((received - invoiced) * (line.price_unit or 0.0)),
                    message='收货数量 %.2f 与开票数量 %.2f 不一致' % (received, invoiced),
                    suggestion='核对入库单与供应商发票数量',
                ))
        return issues, len(orders)

    # ------------------------------------------------------------------
    # 4) 库存估值 ↔ 存货总账
    # ------------------------------------------------------------------
    def _check_stock_ledger(self, run):
        company = self._company().sudo()
        at_date = run.date_to
        try:
            value_by_account = company.get_inventory_value(at_date=at_date)
        except Exception:  # noqa: BLE001
            _logger.exception('豆包AI：读取库存估值失败')
            return [], 0
        if not value_by_account:
            return [self._issue(
                issue_type='no_stock_account', severity='info',
                reference=company.name,
                message='未配置存货估值科目（产品或类别的库存计价科目为空）',
                suggestion='在库存计价科目或产品类别上设置存货科目后再对账',
            )], 0

        account_ids = [account.id for account in value_by_account]
        aml = self.env['account.move.line']
        groups = aml._read_group(
            [
                ('account_id', 'in', account_ids),
                ('company_id', '=', company.id),
                ('parent_state', '=', 'posted'),
                ('date', '<=', at_date),
            ],
            ['account_id'], ['balance:sum'],
        )
        gl_by_account = {}
        for account, balance in groups:
            gl_by_account[account.id] = balance or 0.0

        tol = self.tolerance or 0.0
        issues = []
        for account, value in value_by_account.items():
            gl = gl_by_account.get(account.id, 0.0)
            diff = (value or 0.0) - gl
            if abs(diff) > tol:
                issues.append(self._issue(
                    issue_type='stock_value_diff',
                    severity='critical' if abs(diff) > max(tol * 5, 1000) else 'warning',
                    res_model='account.account', res_id=account.id,
                    reference='%s %s' % (account.code, account.name),
                    amount_expected=value, amount_actual=gl, diff_amount=diff,
                    message='库存估值 %.2f 与总账余额 %.2f 不一致' % (value or 0.0, gl),
                    suggestion='检查存货结转凭证、期间结账与库存估值重算是否完成',
                ))
        return issues, len(value_by_account)
