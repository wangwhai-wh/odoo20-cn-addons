# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.exceptions import UserError

# 资产负债表项目：{项目: [(科目代码前缀, 借贷方向)]}
# 借贷方向 1 = 科目借方余额为正（资产类），-1 = 贷方余额为正（负债/权益/备抵）
BS_ASSETS = [
    ('货币资金', [('1001', 1), ('1002', 1), ('1012', 1)]),
    ('应收票据', [('1121', 1)]),
    ('应收账款', [('1122', 1)]),
    ('预付款项', [('1123', 1)]),
    ('其他应收款', [('1221', 1)]),
    ('存货', [('14', 1)]),
    ('固定资产', [('1601', 1), ('1602', -1)]),
    ('在建工程', [('1604', 1)]),
    ('无形资产', [('1701', 1)]),
    ('长期待摊费用', [('1801', 1)]),
]
BS_LIABILITIES = [
    ('短期借款', [('2001', -1)]),
    ('应付票据', [('2201', -1)]),
    ('应付账款', [('2202', -1)]),
    ('预收款项', [('2131', -1), ('2203', -1)]),
    ('应付职工薪酬', [('2211', -1)]),
    ('应交税费', [('2221', -1)]),
    ('其他应付款', [('2241', -1)]),
    ('长期借款', [('2501', -1)]),
]
BS_EQUITY = [
    ('实收资本（股本）', [('4001', -1)]),
    ('资本公积', [('4002', -1)]),
    ('盈余公积', [('4101', -1)]),
    ('未分配利润', [('4103', -1), ('4104', -1)]),
]

# 利润表项目：借贷方向 1 = 贷方发生为正（收入），-1 = 借方发生为正（成本费用）
IS_ROWS = [
    ('一、营业收入', [('5001', 1), ('5051', 1), ('6001', 1), ('6051', 1)], 'revenue'),
    ('减：营业成本', [('5401', -1), ('6401', -1)], 'expense'),
    ('税金及附加', [('5402', -1), ('6403', -1)], 'expense'),
    ('销售费用', [('5601', -1), ('6601', -1)], 'expense'),
    ('管理费用', [('5602', -1), ('6602', -1)], 'expense'),
    ('财务费用', [('5603', -1), ('6603', -1)], 'expense'),
    ('加：其他收益', [('5111', 1), ('6111', 1)], 'other_income'),
    ('投资收益', [('5101', 1), ('6101', 1)], 'other_income'),
    ('二、营业利润', [], 'sub_operating'),
    ('加：营业外收入', [('5301', 1), ('6301', 1)], 'other_income'),
    ('减：营业外支出', [('5604', -1), ('6711', -1)], 'expense'),
    ('三、利润总额', [], 'sub_pretax'),
    ('减：所得税费用', [('5801', -1), ('6801', -1)], 'expense'),
    ('四、净利润', [], 'sub_net'),
]


class CnReportWizard(models.TransientModel):
    _name = 'cn.report.wizard'
    _description = '账簿与财务报表向导'

    report_type = fields.Selection(
        [
            ('trial', '科目余额表'),
            ('general', '总账'),
            ('detail', '明细账'),
            ('cash', '现金日记账'),
            ('bank', '银行存款日记账'),
            ('balance_sheet', '资产负债表'),
            ('income', '利润表'),
        ],
        string='报表类型', default='trial', required=True,
    )
    date_from = fields.Date(string='开始日期', required=True,
                            default=lambda self: fields.Date.today().replace(month=1, day=1))
    date_to = fields.Date(string='结束日期', required=True, default=fields.Date.today)
    account_ids = fields.Many2many('account.account', string='指定科目',
                                   help='留空表示全部科目（总账/明细账可按科目筛选）')
    include_zero = fields.Boolean(string='显示无发生额科目', default=False)
    company_id = fields.Many2one('res.company', string='公司',
                                 default=lambda self: self.env.company, required=True)

    # ------------------------------------------------------------------
    # 基础数据
    # ------------------------------------------------------------------
    def _accounts(self):
        Account = self.env['account.account']
        domain = [('company_ids', 'in', self.company_id.id)]
        if self.account_ids:
            domain.append(('id', 'in', self.account_ids.ids))
        return Account.search(domain, order='code')

    def _balance_map(self):
        """按科目汇总：期初余额、本期借贷、本年累计借贷（均为 posted）"""
        self.ensure_one()
        self.env.cr.execute(
            """
            SELECT l.account_id,
                   COALESCE(SUM(CASE WHEN l.date < %(d1)s THEN l.balance END), 0),
                   COALESCE(SUM(CASE WHEN l.date >= %(d1)s AND l.date <= %(d2)s THEN l.debit END), 0),
                   COALESCE(SUM(CASE WHEN l.date >= %(d1)s AND l.date <= %(d2)s THEN l.credit END), 0),
                   COALESCE(SUM(CASE WHEN l.date >= %(fy)s AND l.date <= %(d2)s THEN l.debit END), 0),
                   COALESCE(SUM(CASE WHEN l.date >= %(fy)s AND l.date <= %(d2)s THEN l.credit END), 0)
              FROM account_move_line l
              JOIN account_move m ON m.id = l.move_id
             WHERE m.state = 'posted'
               AND l.company_id = %(cid)s
               AND l.date <= %(d2)s
             GROUP BY l.account_id
            """,
            {'d1': self.date_from, 'd2': self.date_to,
             'fy': self.date_to.replace(month=1, day=1),
             'cid': self.company_id.id},
        )
        return {row[0]: row[1:] for row in self.env.cr.fetchall()}

    def _balance_before(self, date):
        self.env.cr.execute(
            """
            SELECT l.account_id, COALESCE(SUM(l.balance), 0)
              FROM account_move_line l
              JOIN account_move m ON m.id = l.move_id
             WHERE m.state = 'posted' AND l.company_id = %s AND l.date < %s
             GROUP BY l.account_id
            """, [self.company_id.id, date])
        return {row[0]: row[1] for row in self.env.cr.fetchall()}

    def _fmt(self, value):
        return '{:,.2f}'.format(value or 0.0)

    @staticmethod
    def _split(balance):
        return (balance, 0.0) if balance >= 0 else (0.0, -balance)

    def _prefix_amount(self, mapping, data, index):
        total = 0.0
        for account in self._accounts():
            code = account.code or ''
            for prefix, direction in mapping:
                if code.startswith(prefix):
                    total += data.get(account.id, (0.0,) * 5)[index] * direction
                    break
        return total

    # ------------------------------------------------------------------
    # 科目余额表
    # ------------------------------------------------------------------
    def _cn_trial_data(self):
        data = self._balance_map()
        rows = []
        total = {'open_debit': 0.0, 'open_credit': 0.0, 'period_debit': 0.0,
                 'period_credit': 0.0, 'year_debit': 0.0, 'year_credit': 0.0,
                 'close_debit': 0.0, 'close_credit': 0.0}
        for account in self._accounts():
            open_bal, p_dr, p_cr, y_dr, y_cr = data.get(account.id, (0.0,) * 5)
            close_bal = open_bal + p_dr - p_cr
            if not self.include_zero and not any([open_bal, p_dr, p_cr, close_bal]):
                continue
            od, oc = self._split(open_bal)
            cd, cc = self._split(close_bal)
            for key, value in (('open_debit', od), ('open_credit', oc),
                               ('period_debit', p_dr), ('period_credit', p_cr),
                               ('year_debit', y_dr), ('year_credit', y_cr),
                               ('close_debit', cd), ('close_credit', cc)):
                total[key] += value
            rows.append({
                'code': account.code, 'name': account.name,
                'open_debit': self._fmt(od), 'open_credit': self._fmt(oc),
                'period_debit': self._fmt(p_dr), 'period_credit': self._fmt(p_cr),
                'year_debit': self._fmt(y_dr), 'year_credit': self._fmt(y_cr),
                'close_debit': self._fmt(cd), 'close_credit': self._fmt(cc),
            })
        total_row = {key: self._fmt(value) for key, value in total.items()}
        total_row.update({'code': '', 'name': '合计', 'total': True})
        return rows, total_row

    # ------------------------------------------------------------------
    # 账簿（总账 / 明细账 / 日记账）
    # ------------------------------------------------------------------
    def _journal_types(self):
        return {'cash': ['cash'], 'bank': ['bank']}.get(self.report_type)

    def _ledger_lines(self, account):
        domain = [
            ('parent_state', '=', 'posted'),
            ('account_id', '=', account.id),
            ('company_id', '=', self.company_id.id),
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
        ]
        types = self._journal_types()
        if types:
            domain.append(('journal_id.type', 'in', types))
        return self.env['account.move.line'].search(domain, order='date, move_id, id')

    def _cn_ledger_blocks(self, monthly=False):
        data = self._balance_map()
        blocks = []
        for account in self._accounts():
            open_bal = data.get(account.id, (0.0,) * 5)[0]
            lines = self._ledger_lines(account)
            rows = []
            running = open_bal
            sum_dr = sum_cr = 0.0
            if monthly:
                buckets = {}
                for line in lines:
                    key = line.date.strftime('%Y-%m')
                    bucket = buckets.setdefault(key, [0.0, 0.0])
                    bucket[0] += line.debit
                    bucket[1] += line.credit
                for key in sorted(buckets):
                    debit, credit = buckets[key]
                    running += debit - credit
                    sum_dr += debit
                    sum_cr += credit
                    rows.append({'date': key, 'voucher': '', 'summary': '本月合计',
                                 'debit': self._fmt(debit) if debit else '',
                                 'credit': self._fmt(credit) if credit else '',
                                 'balance': self._fmt(running)})
            else:
                for line in lines:
                    running += line.balance
                    sum_dr += line.debit
                    sum_cr += line.credit
                    rows.append({
                        'date': line.date.strftime('%Y-%m-%d'),
                        'voucher': line.move_id.cn_voucher_label or line.move_id.name,
                        'summary': (line.name or line.move_id.ref or '')[:40],
                        'debit': self._fmt(line.debit) if line.debit else '',
                        'credit': self._fmt(line.credit) if line.credit else '',
                        'balance': self._fmt(running),
                    })
            if not rows and not self.include_zero and not open_bal:
                continue
            od, oc = self._split(open_bal)
            cd, cc = self._split(running)
            blocks.append({
                'account': '%s %s' % (account.code, account.name),
                'open_debit': self._fmt(od), 'open_credit': self._fmt(oc),
                'rows': rows,
                'sum_debit': self._fmt(sum_dr), 'sum_credit': self._fmt(sum_cr),
                'close_debit': self._fmt(cd), 'close_credit': self._fmt(cc),
            })
        return blocks

    def _cn_all_ledger_data(self):
        """给 QWeb 用的统一入口"""
        self.ensure_one()
        if self.report_type == 'trial':
            rows, total = self._cn_trial_data()
            return {'type': 'trial', 'rows': rows, 'total': total}
        if self.report_type == 'general':
            return {'type': 'general', 'blocks': self._cn_ledger_blocks(monthly=True)}
        return {'type': 'detail', 'blocks': self._cn_ledger_blocks(monthly=False)}

    # ------------------------------------------------------------------
    # 资产负债表
    # ------------------------------------------------------------------
    def _bs_rows(self, mapping, end_map, begin_map):
        rows = []
        for label, prefixes in mapping:
            end = begin = 0.0
            for account in self._accounts():
                code = account.code or ''
                for prefix, direction in prefixes:
                    if code.startswith(prefix):
                        end += end_map.get(account.id, 0.0) * direction
                        begin += begin_map.get(account.id, 0.0) * direction
                        break
            rows.append({'label': label, 'end': self._fmt(end), 'begin': self._fmt(begin),
                         'end_raw': end, 'begin_raw': begin})
        return rows

    def _cn_bs_data(self):
        self.ensure_one()
        data = self._balance_map()
        # 期末余额 = 期初 + 本期借方 - 本期贷方
        end_map = {account_id: values[0] + values[1] - values[2]
                   for account_id, values in data.items()}
        begin_map = self._balance_before(self.date_to.replace(month=1, day=1))
        assets = self._bs_rows(BS_ASSETS, end_map, begin_map)
        liabilities = self._bs_rows(BS_LIABILITIES, end_map, begin_map)
        equity = self._bs_rows(BS_EQUITY, end_map, begin_map)
        return {
            'assets': assets,
            'liabilities': liabilities,
            'equity': equity,
            'asset_total': self._fmt(sum(r['end_raw'] for r in assets)),
            'asset_total_begin': self._fmt(sum(r['begin_raw'] for r in assets)),
            'liab_total': self._fmt(sum(r['end_raw'] for r in liabilities)),
            'liab_total_begin': self._fmt(sum(r['begin_raw'] for r in liabilities)),
            'equity_total': self._fmt(sum(r['end_raw'] for r in equity)),
            'equity_total_begin': self._fmt(sum(r['begin_raw'] for r in equity)),
            'total_le': self._fmt(sum(r['end_raw'] for r in liabilities) + sum(r['end_raw'] for r in equity)),
            'total_le_begin': self._fmt(sum(r['begin_raw'] for r in liabilities) + sum(r['begin_raw'] for r in equity)),
        }

    # ------------------------------------------------------------------
    # 利润表
    # ------------------------------------------------------------------
    def _cn_is_data(self):
        self.ensure_one()
        data = self._balance_map()

        def amount(prefixes, period=True):
            """period=True 取本期发生额，False 取本年累计"""
            idx = 2 if period else 4
            total = 0.0
            for account in self._accounts():
                code = account.code or ''
                for prefix, direction in prefixes:
                    if code.startswith(prefix):
                        values = data.get(account.id, (0.0,) * 5)
                        total += (values[idx] - values[idx - 1]) * direction
                        break
            return total

        mapping = {label: prefixes for label, prefixes, _kind in IS_ROWS}
        rev_p, rev_y = amount(mapping['一、营业收入']), amount(mapping['一、营业收入'], False)
        cost_labels = ['减：营业成本', '税金及附加', '销售费用', '管理费用', '财务费用']
        cost_p = sum(amount(mapping[label]) for label in cost_labels)
        cost_y = sum(amount(mapping[label], False) for label in cost_labels)
        oth_p = sum(amount(mapping[label]) for label in ('加：其他收益', '投资收益'))
        oth_y = sum(amount(mapping[label], False) for label in ('加：其他收益', '投资收益'))
        op_p, op_y = rev_p - cost_p + oth_p, rev_y - cost_y + oth_y
        nonin_p, nonin_y = amount(mapping['加：营业外收入']), amount(mapping['加：营业外收入'], False)
        nonout_p, nonout_y = amount(mapping['减：营业外支出']), amount(mapping['减：营业外支出'], False)
        pre_p = op_p + nonin_p - nonout_p
        pre_y = op_y + nonin_y - nonout_y
        tax_p, tax_y = amount(mapping['减：所得税费用']), amount(mapping['减：所得税费用'], False)
        net_p, net_y = pre_p - tax_p, pre_y - tax_y

        subtotals = {
            'sub_operating': (op_p, op_y),
            'sub_pretax': (pre_p, pre_y),
            'sub_net': (net_p, net_y),
        }
        rows = []
        for label, prefixes, kind in IS_ROWS:
            if kind in subtotals:
                period, ytd = subtotals[kind]
            else:
                period, ytd = amount(prefixes), amount(prefixes, False)
            rows.append({'label': label, 'period': self._fmt(period),
                         'ytd': self._fmt(ytd), 'kind': kind})
        return rows

    def _cn_statement_data(self):
        self.ensure_one()
        if self.report_type == 'balance_sheet':
            return {'type': 'balance_sheet', **self._cn_bs_data()}
        return {'type': 'income', 'rows': self._cn_is_data()}

    # ------------------------------------------------------------------
    def action_print(self):
        self.ensure_one()
        if self.date_from > self.date_to:
            raise UserError('开始日期不能晚于结束日期。')
        xmlid = 'l10n_cn_plus.action_report_cn_ledger' \
            if self.report_type in ('trial', 'general', 'detail', 'cash', 'bank') \
            else 'l10n_cn_plus.action_report_cn_statement'
        return self.env.ref(xmlid).report_action(self)
