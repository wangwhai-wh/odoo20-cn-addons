# -*- coding: utf-8 -*-
import re
from datetime import timedelta

from odoo import fields, models
from odoo.exceptions import UserError

from ..models.cn_pl_line import PL_ACCOUNT_TYPES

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

# ---------------------------------------------------------------------------
# 新列报准则口径：《企业会计准则第30号——财务报表列报》（财会〔2026〕11号）
#   利润表损益按 经营 / 投资 / 筹资 / 所得税费用 / 终止经营 五类列报，
#   并新增「经营利润」「经营及投资利润」「持续经营利润总额/净利润」等合计项。
# 科目归类顺序：4 位准则科目编码 → 科目名称关键字 → 科目类型兜底。
# ---------------------------------------------------------------------------
NEW_CODE_RULES = [
    ('6601', 'sell'), ('5601', 'sell'),
    ('6602', 'admin'), ('5602', 'admin'),
    ('6603', 'fin'), ('5603', 'fin'), ('6604', 'rd'),
    ('6403', 'tax'), ('5402', 'tax'), ('5403', 'tax'),
    ('6401', 'op_cost'), ('6402', 'op_cost'), ('5401', 'op_cost'), ('5405', 'op_cost'),
    ('6001', 'op_rev'), ('6051', 'op_rev'), ('5001', 'op_rev'), ('5051', 'op_rev'),
    ('6701', 'asset_impair'), ('6702', 'credit_impair'),
    ('6101', 'fv'), ('6102', 'fv'),
    ('6111', 'invest'), ('5101', 'invest'),
    ('6115', 'disposal'),
    ('6301', 'nonop_in'), ('5301', 'nonop_in'),
    ('6711', 'nonop_out'), ('5711', 'nonop_out'),
    ('6801', 'income_tax'), ('5801', 'income_tax'),
    ('6901', 'oci'),
]

NEW_NAME_RULES = [
    (('所得税', 'income tax'), 'income_tax'),
    (('其他综合收益', 'other comprehensive'), 'oci'),
    (('终止经营', 'discontinued'), 'discontinued'),
    (('信用减值', 'credit loss'), 'credit_impair'),
    (('资产减值', 'impairment'), 'asset_impair'),
    (('投资收益', '股利收入', 'investment income'), 'invest'),
    (('公允价值', 'fair value'), 'fv'),
    (('处置', 'disposal'), 'disposal'),
    (('营业外', 'non-operating'), 'nonop'),
    (('研发', 'rd expense', 'research'), 'rd'),
    (('销售费用', 'sales expense'), 'sell'),
    (('税金', '营业税金', 'surcharge'), 'tax'),
    (('汇兑', 'exchange'), 'fin_op'),
    (('利息', 'interest'), 'interest_exp'),
    (('财务费用', '银行费用', 'bank fee', '手续费'), 'interest_exp'),
    (('其他收益', 'other income'), 'other_income'),
]

# 费用侧科目（金额以借方为正）；其余收益侧科目以贷方为正
NEW_EXPENSE_BUCKETS = {
    'op_cost', 'tax', 'sell', 'admin', 'rd', 'fin_op',
    'asset_impair', 'credit_impair', 'nonop_out', 'interest_exp', 'income_tax',
}


class CnReportWizard(models.TransientModel):
    _name = 'cn.report.wizard'
    _description = '账簿与财务报表向导'

    report_type = fields.Selection(
        [
            ('trial', '科目余额表'),
            ('trial_balance', '试算平衡表'),
            ('partner_ledger', '客商往来分类账'),
            ('general', '总账'),
            ('detail', '明细账'),
            ('cash', '现金日记账'),
            ('bank', '银行存款日记账'),
            ('balance_sheet', '资产负债表'),
            ('income', '利润表'),
            ('income_new', '利润表（新准则五类·分析填列）'),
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
    compare_mode = fields.Selection(
        [('none', '不比较'), ('yoy', '仅同比（上年同期）'), ('both', '同比 + 环比')],
        string='比较列', default='both', required=True,
        help='同比：与上年同一自然期间比较；环比：与紧邻的上一个等长期间比较。'
             '利润表打印时自动切换为横向纸张。')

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
    def _cn_shift_year(value, years=-1):
        """按年平移日期，2 月 29 日退化为 2 月 28 日。"""
        try:
            return value.replace(year=value.year + years)
        except ValueError:
            return value.replace(year=value.year + years, day=28)

    def _cn_compare_bounds(self):
        """返回 (本期, 上年同期, 上期) 三组日期区间。

        本期 = date_from ~ date_to；
        同比 = 同一自然期间上移一年；
        环比 = 紧邻的、与本期间等长的上一个期间。
        """
        self.ensure_one()
        d1, d2 = self.date_from, self.date_to
        yoy = (self._cn_shift_year(d1), self._cn_shift_year(d2))
        span = (d2 - d1).days + 1
        prev_to = d1 - timedelta(days=1)
        prev = (prev_to - timedelta(days=span - 1), prev_to)
        return (d1, d2), yoy, prev

    @staticmethod
    def _cn_fmt_diff(value):
        if abs(value) < 0.005:
            return '—'
        return '{:,.2f}'.format(value)

    @staticmethod
    def _cn_fmt_pct(value, base):
        """增减率：基期 0 打「—」；基期为亏损时按 扭亏 / 减亏 / 增亏 表述。"""
        if abs(base) < 0.005:
            return '—'
        if base < 0:
            cur = base + value
            if cur >= 0:
                return '扭亏'
            if value > 0:
                return '减亏 {:.2f}%'.format(value / abs(base) * 100.0)
            return '增亏 {:.2f}%'.format(-value / abs(base) * 100.0)
        return '{:.2f}%'.format(value / abs(base) * 100.0)

    def _cn_fill_compare(self, row, cur, yoy, prev=None):
        """把同比 / 环比六列塞进行字典；prev 为 None 表示不比较环比。"""
        row['yoy'] = self._fmt(yoy)
        row['yoy_diff'] = self._cn_fmt_diff(cur - yoy)
        row['yoy_pct'] = self._cn_fmt_pct(cur - yoy, yoy)
        if prev is None:
            row['prev'] = row['prev_diff'] = row['prev_pct'] = '—'
        else:
            row['prev'] = self._fmt(prev)
            row['prev_diff'] = self._cn_fmt_diff(cur - prev)
            row['prev_pct'] = self._cn_fmt_pct(cur - prev, prev)
        return row

    def _cn_flow_map(self, date_from, date_to):
        """区间内按科目汇总借贷发生额：{科目id: (借方, 贷方)}。"""
        self.env.cr.execute(
            """
            SELECT l.account_id,
                   COALESCE(SUM(l.debit), 0),
                   COALESCE(SUM(l.credit), 0)
              FROM account_move_line l
              JOIN account_move m ON m.id = l.move_id
             WHERE m.state = 'posted'
               AND l.company_id = %s
               AND l.date >= %s
               AND l.date <= %s
             GROUP BY l.account_id
            """, [self.company_id.id, date_from, date_to])
        return {row[0]: (row[1], row[2]) for row in self.env.cr.fetchall()}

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
    # 试算平衡表
    # ------------------------------------------------------------------
    def _cn_trial_balance_data(self):
        """全部科目借贷平衡校验：期初 / 本期 / 期末 借方合计 vs 贷方合计。"""
        data = self._balance_map()
        open_dr = open_cr = period_dr = period_cr = close_dr = close_cr = 0.0
        for account in self._accounts():
            open_bal, p_dr, p_cr, _y_dr, _y_cr = data.get(account.id, (0.0,) * 5)
            close_bal = open_bal + p_dr - p_cr
            od, oc = self._split(open_bal)
            cd, cc = self._split(close_bal)
            open_dr += od; open_cr += oc
            period_dr += p_dr; period_cr += p_cr
            close_dr += cd; close_cr += cc
        rows = [
            {'label': '期初余额', 'dr': open_dr, 'cr': open_cr},
            {'label': '本期发生额', 'dr': period_dr, 'cr': period_cr},
            {'label': '期末余额', 'dr': close_dr, 'cr': close_cr},
        ]
        for row in rows:
            row['dr_fmt'] = self._fmt(row['dr'])
            row['cr_fmt'] = self._fmt(row['cr'])
            row['diff'] = round(row['dr'] - row['cr'], 2) + 0.0
            row['diff_fmt'] = self._fmt(row['diff'])
        balanced = all(abs(r['diff']) < 0.005 for r in rows)
        return {
            'type': 'trial_balance',
            'rows': rows,
            'balanced': balanced,
            'status': '借贷平衡' if balanced else '借贷不平衡，请核对凭证',
        }

    # ------------------------------------------------------------------
    # 客商往来分类账
    # ------------------------------------------------------------------
    def _cn_partner_data(self):
        """按客商汇总往来期初、本期借贷、期末余额（仅挂了往来单位的分录）。"""
        self.env.cr.execute(
            """
            SELECT p.id, p.name,
                   COALESCE(MAX(p.customer_rank), 0) AS cust,
                   COALESCE(MAX(p.supplier_rank), 0) AS supp,
                   COALESCE(SUM(CASE WHEN l.date < %(d1)s THEN l.balance END), 0),
                   COALESCE(SUM(CASE WHEN l.date >= %(d1)s AND l.date <= %(d2)s THEN l.debit END), 0),
                   COALESCE(SUM(CASE WHEN l.date >= %(d1)s AND l.date <= %(d2)s THEN l.credit END), 0),
                   COUNT(l.id)
              FROM account_move_line l
              JOIN account_move m ON m.id = l.move_id
              JOIN res_partner p ON p.id = l.partner_id
             WHERE m.state = 'posted'
               AND l.company_id = %(cid)s
               AND l.date <= %(d2)s
             GROUP BY p.id, p.name
             ORDER BY p.name
            """,
            {'d1': self.date_from, 'd2': self.date_to, 'cid': self.company_id.id},
        )
        rows = []
        totals = {'open_dr': 0.0, 'open_cr': 0.0, 'dr': 0.0, 'cr': 0.0,
                  'close_dr': 0.0, 'close_cr': 0.0}
        for pid, name, cust, supp, open_bal, p_dr, p_cr, lines in self.env.cr.fetchall():
            close_bal = open_bal + p_dr - p_cr
            if not self.include_zero and not any([open_bal, p_dr, p_cr, close_bal]):
                continue
            od, oc = self._split(open_bal)
            cd, cc = self._split(close_bal)
            kind = '客户' if cust else ('供应商' if supp else '往来单位')
            totals['open_dr'] += od; totals['open_cr'] += oc
            totals['dr'] += p_dr; totals['cr'] += p_cr
            totals['close_dr'] += cd; totals['close_cr'] += cc
            rows.append({
                'partner': name or ('#%s' % pid), 'kind': kind, 'lines': lines,
                'open_dr': self._fmt(od), 'open_cr': self._fmt(oc),
                'dr': self._fmt(p_dr), 'cr': self._fmt(p_cr),
                'close_dr': self._fmt(cd), 'close_cr': self._fmt(cc),
            })
        total_row = {k: self._fmt(v) for k, v in totals.items()}
        total_row.update({'partner': '合计', 'kind': '', 'lines': sum(r['lines'] for r in rows)})
        return {'type': 'partner_ledger', 'rows': rows, 'total': total_row}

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
        if self.report_type == 'trial_balance':
            return self._cn_trial_balance_data()
        if self.report_type == 'partner_ledger':
            return self._cn_partner_data()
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
    IS_COST_LABELS = ('减：营业成本', '税金及附加', '销售费用', '管理费用', '财务费用')

    def _cn_is_rows(self, flows):
        """旧口径利润表：按科目前缀汇总，返回 [(项目, 金额, 类型)]。"""
        def amount(prefixes):
            total = 0.0
            for account in self._accounts():
                code = account.code or ''
                for prefix, direction in prefixes:
                    if code.startswith(prefix):
                        dr, cr = flows.get(account.id, (0.0, 0.0))
                        total += (cr - dr) * direction
                        break
            return total

        mapping = {label: prefixes for label, prefixes, _kind in IS_ROWS}
        rev = amount(mapping['一、营业收入'])
        cost = sum(amount(mapping[label]) for label in self.IS_COST_LABELS)
        oth = sum(amount(mapping[label]) for label in ('加：其他收益', '投资收益'))
        op = rev - cost + oth
        nonop = amount(mapping['加：营业外收入']) - amount(mapping['减：营业外支出'])
        pretax = op + nonop
        net = pretax - amount(mapping['减：所得税费用'])
        subtotals = {'sub_operating': op, 'sub_pretax': pretax, 'sub_net': net}
        rows = []
        for label, prefixes, kind in IS_ROWS:
            amt = subtotals[kind] if kind in subtotals else amount(prefixes)
            rows.append((label, amt, kind))
        return rows

    def _cn_is_data(self):
        self.ensure_one()
        (c1, c2), (y1, y2), (p1, p2) = self._cn_compare_bounds()
        cur_rows = self._cn_is_rows(self._cn_flow_map(c1, c2))
        yoy_rows = self._cn_is_rows(self._cn_flow_map(y1, y2)) \
            if self.compare_mode != 'none' else []
        prev_rows = self._cn_is_rows(self._cn_flow_map(p1, p2)) \
            if self.compare_mode == 'both' else []
        ytd_rows = self._cn_is_rows(self._cn_flow_map(c2.replace(month=1, day=1), c2))
        rows = []
        for idx, (label, amount_value, kind) in enumerate(cur_rows):
            row = {'label': label, 'period': self._fmt(amount_value),
                   'ytd': self._fmt(ytd_rows[idx][1]), 'kind': kind}
            if self.compare_mode != 'none':
                self._cn_fill_compare(
                    row, amount_value, yoy_rows[idx][1],
                    prev_rows[idx][1] if prev_rows else None)
            rows.append(row)
        return rows
    def _cn_pl_lines(self):
        return self.env['cn.pl.line'].search([('active', '=', True)], order='sequence, id')

    def _cn_pl_scope_accounts(self):
        """参与利润表取数的科目：损益类。"""
        return self._accounts().filtered(lambda a: a.account_type in PL_ACCOUNT_TYPES)

    def _cn_pl_account_line_map(self, lines):
        """科目 → 利润表项目行（不含凭证行覆盖）。"""
        items = lines.filtered(lambda line: line.line_type == 'item')
        # 匹配顺序：先看匹配优先级（大者优先），再按行次
        items = items.sorted(lambda line: (-line.match_priority, line.sequence, line.id))
        by_legacy = {}
        for line in items.sorted('sequence'):
            if line.legacy_bucket and line.legacy_bucket not in by_legacy:
                by_legacy[line.legacy_bucket] = line
        mapping = {}
        for account in self._cn_pl_scope_accounts():
            if account.cn_pl_line_id and account.cn_pl_line_id.line_type == 'item':
                mapping[account.id] = account.cn_pl_line_id
                continue
            code = (account.code or '').strip()
            name = account.name or ''
            low = name.lower()
            hit = items.filtered(lambda line: line._cn_match(code, name, low))[:1]
            if not hit:
                bucket = self._cn_new_bucket(account)
                if bucket:
                    hit = by_legacy.get(bucket, False)
            mapping[account.id] = hit or False
        return mapping

    def _cn_pl_amounts(self, date_from=None, date_to=None):
        """按 (科目, 凭证行级归类) 汇总指定区间的借贷发生额。"""
        date_from = date_from or self.date_from
        date_to = date_to or self.date_to
        accounts = self._cn_pl_scope_accounts()
        if not accounts:
            return {}
        self.env.cr.execute(
            """
            SELECT l.account_id,
                   COALESCE(l.cn_pl_line_id, 0) AS line_id,
                   COALESCE(SUM(l.debit), 0),
                   COALESCE(SUM(l.credit), 0)
              FROM account_move_line l
              JOIN account_move m ON m.id = l.move_id
             WHERE m.state = 'posted'
               AND l.company_id = %(cid)s
               AND l.date >= %(d1)s
               AND l.date <= %(d2)s
               AND l.account_id IN %(accs)s
             GROUP BY l.account_id, COALESCE(l.cn_pl_line_id, 0)
            """,
            {'d1': date_from, 'd2': date_to,
             'cid': self.company_id.id,
             'accs': tuple(accounts.ids)},
        )
        return {tuple(row[:2]): tuple(row[2:]) for row in self.env.cr.fetchall()}

    @staticmethod
    def _cn_eval_formula(expr, by_code, cat_totals, equity):
        """计算合计公式：支持项目代码、CAT(类别)、EQUITY() 与四则运算。"""
        if not expr:
            return 0.0
        text = expr.replace(' ', '')
        for cat in ('op', 'inv', 'fin', 'tax', 'disc', 'oci'):
            text = text.replace('CAT(%s)' % cat, '(%.10f)' % cat_totals.get(cat, 0.0))
        text = text.replace('EQUITY()', '(%.10f)' % equity)

        def _repl(match):
            code = match.group(0)
            if code in by_code:
                return '(%.10f)' % by_code[code]
            raise KeyError(code)

        text = re.sub(r'[A-Za-z_][A-Za-z0-9_]*', _repl, text)
        if not re.match(r'^[-+*/().0-9\s]+$', text):
            raise UserError('利润表合计公式含非法字符：%s' % expr)
        return eval(text, {'__builtins__': {}}, {})  # noqa: S307

    def _cn_pl_values(self, date_from=None, date_to=None):
        """算指定区间内一张新准则利润表的全部行值。

        返回 {'display': {行id: 列示金额}, 'weighted': {行id: 带方向金额},
              'by_code': {项目代码: 金额}, 'cat_totals': {类别: 合计}, 'unclassified': 未归类净额}
        """
        date_from = date_from or self.date_from
        date_to = date_to or self.date_to
        lines = self._cn_pl_lines()
        account_map = self._cn_pl_account_line_map(lines)
        amounts = self._cn_pl_amounts(date_from, date_to)
        accounts = self.env['account.account'].browse(
            list({key[0] for key in amounts}))
        # 权益法口径：科目勾了标志，或科目名里带「权益法」
        equity_acc_ids = {
            account.id for account in accounts
            if account.cn_equity_method or '权益法' in (account.name or '')
        }
        display, weighted = {}, {}
        unclassified = 0.0
        equity = 0.0
        for (acc_id, line_id), vals in amounts.items():
            dr, cr = vals[0], vals[1]
            if not dr and not cr:
                continue
            line = self.env['cn.pl.line'].browse(line_id) if line_id else account_map.get(acc_id)
            if not line or not line.exists():
                unclassified += cr - dr
                continue
            raw = (dr - cr) if line.balance_mode == 'debit' else (cr - dr)
            signed = -raw if line.sign == 'minus' else raw
            display[line.id] = display.get(line.id, 0.0) + raw
            weighted[line.id] = weighted.get(line.id, 0.0) + signed
            if acc_id in equity_acc_ids:
                equity += signed

        cat_totals = {}
        for line in lines:
            if line.line_type == 'item' and not line.skip_total:
                cat_totals[line.category] = cat_totals.get(line.category, 0.0) \
                    + weighted.get(line.id, 0.0)

        by_code = {line.code: weighted.get(line.id, 0.0)
                   for line in lines if line.line_type == 'item'}
        pending = [line for line in lines if line.line_type != 'item']
        for _pass in range(6):
            if not pending:
                break
            todo = []
            for line in pending:
                try:
                    by_code[line.code] = self._cn_eval_formula(
                        line.formula, by_code, cat_totals, equity)
                except KeyError:
                    todo.append(line)
            if len(todo) == len(pending):
                raise UserError('利润表合计公式存在循环引用或引用了不存在的项目代码：%s'
                                % '、'.join(line.code for line in todo))
            pending = todo

        return {'display': display, 'weighted': weighted, 'by_code': by_code,
                'cat_totals': cat_totals, 'unclassified': unclassified}
    def _cn_is_new_data(self):
        """新准则利润表：本期 / 上年同期 / 上期 / 本年累计 四组金额，附同比环比变动。"""
        self.ensure_one()
        lines = self._cn_pl_lines()
        if not lines:
            return self._cn_is_new_data_legacy()
        (c1, c2), (y1, y2), (p1, p2) = self._cn_compare_bounds()
        cur = self._cn_pl_values(c1, c2)
        yoy = self._cn_pl_values(y1, y2) if self.compare_mode != 'none' else None
        prev = self._cn_pl_values(p1, p2) if self.compare_mode == 'both' else None
        ytd = self._cn_pl_values(c2.replace(month=1, day=1), c2)

        def pick(vals, line):
            if vals is None:
                return 0.0
            if line.line_type == 'item':
                return vals['display'].get(line.id, 0.0)
            return vals['by_code'].get(line.code, 0.0)

        rows = []
        for line in lines:
            cur_amt = pick(cur, line)
            row = {'label': line.name,
                   'period': self._fmt(cur_amt),
                   'ytd': self._fmt(pick(ytd, line)),
                   'kind': 'new', 'bold': line.bold}
            if self.compare_mode != 'none':
                self._cn_fill_compare(row, cur_amt, pick(yoy, line),
                                      pick(prev, line) if prev else None)
            rows.append(row)
        cur_amt = cur['unclassified']
        row = {'label': '校验：未归类损益净额（应为 0.00）',
               'period': self._fmt(cur_amt),
               'ytd': self._fmt(ytd['unclassified']),
               'kind': 'new', 'bold': False}
        if self.compare_mode != 'none':
            self._cn_fill_compare(row, cur_amt, yoy['unclassified'],
                                  prev['unclassified'] if prev else None)
        rows.append(row)
        return rows
    def _cn_pl_basis_note(self):
        """报表页眉的编制口径说明，附带行定义与未归类科目数。"""
        self.ensure_one()
        lines = self._cn_pl_lines()
        if not lines:
            return ''
        accounts = self._cn_pl_scope_accounts()
        account_map = self._cn_pl_account_line_map(lines)
        unset = accounts.filtered(lambda a: not account_map.get(a.id))
        return '行定义 %d 行；未归类科目 %d 个%s' % (
            len(lines), len(unset),
            ('（%s）' % '、'.join(unset.mapped('code')[:8])) if unset else '')

    # ------------------------------------------------------------------
    # 利润表（新列报准则五类：经营 / 投资 / 筹资 / 所得税 / 终止经营）
    # ------------------------------------------------------------------
    def _cn_new_bucket(self, account):
        """把一个科目归到新准则的损益类别；无法归类返回 None。"""
        code = (account.code or '').strip()
        name = account.name or ''
        low = name.lower()
        for prefix, bucket in NEW_CODE_RULES:
            if code.startswith(prefix):
                if bucket == 'fin':
                    # 财务费用：汇兑损益属经营，利息与筹资费用属筹资
                    return 'fin_op' if ('汇兑' in name or 'exchange' in low) else 'interest_exp'
                return bucket
        for words, bucket in NEW_NAME_RULES:
            if any(w in name or w in low for w in words):
                if bucket == 'nonop':
                    return 'nonop_in' if account.account_type in ('income', 'income_other') else 'nonop_out'
                return bucket
        typ = account.account_type
        if typ in ('income', 'income_other'):
            return 'op_rev'
        if typ == 'expense_direct_cost':
            return 'op_cost'
        if typ == 'expense':
            return 'admin'
        return None

    def _cn_new_buckets(self, data):
        """返回 (本期, 本年累计) 两个 {bucket: 金额}，费用侧借方正、收益侧贷方正。"""
        period, ytd = {}, {}
        for account in self._accounts():
            bucket = self._cn_new_bucket(account)
            if not bucket:
                continue
            values = data.get(account.id, (0.0,) * 5)
            if bucket in NEW_EXPENSE_BUCKETS:
                p_amt, y_amt = values[1] - values[2], values[3] - values[4]
            else:
                p_amt, y_amt = values[2] - values[1], values[4] - values[3]
            period[bucket] = period.get(bucket, 0.0) + p_amt
            ytd[bucket] = ytd.get(bucket, 0.0) + y_amt
        return period, ytd

    @staticmethod
    def _cn_new_rows(values):
        def g(bucket):
            return values.get(bucket, 0.0)

        op_rev, op_cost = g('op_rev'), g('op_cost')
        tax, sell, admin, rd = g('tax'), g('sell'), g('admin'), g('rd')
        fin_op = g('fin_op')
        other_income = g('other_income')
        credit_impair, asset_impair = g('credit_impair'), g('asset_impair')
        nonop_net = g('nonop_in') - g('nonop_out')
        op_profit = (op_rev - op_cost - tax - sell - admin - rd - fin_op
                     + other_income - credit_impair - asset_impair + nonop_net)
        invest, fv, disposal = g('invest'), g('fv'), g('disposal')
        oi_profit = op_profit + invest + fv + disposal
        interest = g('interest_exp')
        pretax = oi_profit - interest
        income_tax = g('income_tax')
        cont_net = pretax - income_tax
        discontinued = g('discontinued')
        net = cont_net + discontinued
        oci = g('oci')
        return [
            ('一、经营收入', op_rev, False),
            ('减：经营成本', op_cost, False),
            ('税金及附加', tax, False),
            ('销售费用', sell, False),
            ('管理费用', admin, False),
            ('研发费用', rd, False),
            ('财务费用（汇兑等经营损益）', fin_op, False),
            ('加：其他收益', other_income, False),
            ('减：信用减值损失', credit_impair, False),
            ('减：资产减值损失', asset_impair, False),
            ('加：营业外收支净额', nonop_net, False),
            ('二、经营利润', op_profit, True),
            ('加：投资收益', invest, False),
            ('公允价值变动损益', fv, False),
            ('非流动资产处置损益', disposal, False),
            ('三、经营及投资利润（即筹资和所得税前利润）', oi_profit, True),
            ('减：利息费用（筹资类别）', interest, False),
            ('四、持续经营利润总额', pretax, True),
            ('减：所得税费用', income_tax, False),
            ('五、持续经营净利润', cont_net, True),
            ('加：终止经营净利润', discontinued, False),
            ('六、净利润', net, True),
            ('其他综合收益（税后）', oci, False),
            ('七、综合收益总额', net + oci, True),
        ]

    def _cn_is_new_data_legacy(self):
        self.ensure_one()
        data = self._balance_map()
        period, ytd = self._cn_new_buckets(data)
        p_rows, y_rows = self._cn_new_rows(period), self._cn_new_rows(ytd)
        rows = []
        for (label, p_amt, bold), (_l2, y_amt, _b2) in zip(p_rows, y_rows):
            rows.append({'label': label, 'period': self._fmt(p_amt), 'ytd': self._fmt(y_amt),
                         'kind': 'new', 'bold': bold})
        return rows

    def _cn_statement_data(self):
        self.ensure_one()
        if self.report_type == 'balance_sheet':
            return {'type': 'balance_sheet', **self._cn_bs_data()}
        (c1, c2), (y1, y2), (p1, p2) = self._cn_compare_bounds()
        spans = '本期 %s ~ %s' % (c1, c2)
        if self.compare_mode != 'none':
            spans += '；同比 %s ~ %s' % (y1, y2)
        if self.compare_mode == 'both':
            spans += '；环比 %s ~ %s' % (p1, p2)
        if self.report_type == 'income_new':
            basis = ('《企业会计准则第30号——财务报表列报》财会〔2026〕11号 '
                     '（境内外同时上市及境外上市企业 2027-01-01、其他境内上市企业 2029-01-01、'
                     '非上市企业 2030-01-01 起执行，允许提前执行）')
            note = self._cn_pl_basis_note()
            return {
                'type': 'income_new',
                'title': '利润表（新列报准则五类·分析填列）',
                'basis': basis + ('；' + note if note else ''),
                'compare': self.compare_mode,
                'spans': spans,
                'rows': self._cn_is_new_data(),
            }
        return {'type': 'income', 'title': '利润表', 'compare': self.compare_mode,
                'spans': spans, 'rows': self._cn_is_data()}
    def action_print(self):
        self.ensure_one()
        if self.date_from > self.date_to:
            raise UserError('开始日期不能晚于结束日期。')
        if self.report_type in ('trial', 'trial_balance', 'partner_ledger',
                                'general', 'detail', 'cash', 'bank'):
            xmlid = 'l10n_cn_plus.action_report_cn_ledger'
        elif self.report_type in ('income', 'income_new'):
            xmlid = 'l10n_cn_plus.action_report_cn_statement_wide'
        else:
            xmlid = 'l10n_cn_plus.action_report_cn_statement'
        return self.env.ref(xmlid).report_action(self)
