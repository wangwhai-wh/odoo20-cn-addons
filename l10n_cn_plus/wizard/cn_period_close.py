# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError

PL_TYPES = ('income', 'income_other', 'expense', 'expense_direct_cost', 'expense_depreciation')


class CnPeriodClose(models.TransientModel):
    _name = 'cn.period.close'
    _description = '期末结转（结转损益 / 年结）'

    close_type = fields.Selection(
        [('pl', '结转本期损益到本年利润'), ('year', '年末结转本年利润到利润分配')],
        string='结转类型', default='pl', required=True,
    )
    date_from = fields.Date(string='开始日期', required=True, default=lambda self: fields.Date.today().replace(day=1))
    date_to = fields.Date(string='结束日期', required=True, default=fields.Date.today)
    journal_id = fields.Many2one('account.journal', string='凭证日记账',
                                 domain=[('type', '=', 'general')])
    line_ids = fields.One2many('cn.period.close.line', 'wizard_id', string='预览', readonly=True)

    # ------------------------------------------------------------------
    def _get_journal(self):
        self.ensure_one()
        if self.journal_id:
            return self.journal_id
        journal = self.env['account.journal'].search(
            [('type', '=', 'general'), ('company_id', '=', self.env.company.id)], limit=1)
        if not journal:
            raise UserError('没有找到「杂项」日记账，请先在会计设置里创建。')
        return journal

    def _find_account(self, prefix, account_type=None):
        domain = [('company_ids', 'in', self.env.company.id), ('code', '=like', prefix + '%')]
        if account_type:
            domain.append(('account_type', '=', account_type))
        account = self.env['account.account'].search(domain, order='code', limit=1)
        if not account:
            raise UserError('找不到科目 %s，请先载入中国科目表。' % prefix)
        return account

    def _profit_account(self):
        """本年利润（权益类，未分配利润属性）"""
        account = self.env['account.account'].search([
            ('company_ids', 'in', self.env.company.id),
            ('account_type', '=', 'equity_unaffected'),
            ('code', '=like', '4103%'),
        ], limit=1)
        return account or self._find_account('4103', 'equity_unaffected')

    def _retained_account(self):
        """利润分配—未分配利润。l10n_cn 的企业会计准则科目表只给了提取盈余公积明细，
        这里优先找现成的「未分配利润」，找不到就补建 4104.99。"""
        company = self.env.company
        Account = self.env['account.account']
        domain = [('company_ids', 'in', company.id), ('code', '=like', '4104%')]
        for keyword in ('未分配利润', 'Undistributed', 'Retained Earnings'):
            account = Account.search(domain + [('name', 'ilike', keyword)], limit=1)
            if account:
                return account
        account = Account.search([('company_ids', 'in', company.id), ('code', '=', '4104.99')], limit=1)
        if account:
            return account
        parent = Account.search([('company_ids', 'in', company.id), ('code', '=', '4104')], limit=1)
        vals = {
            'code': '4104.99',
            'name': '利润分配 - 未分配利润',
            'account_type': 'equity',
            'company_ids': [(6, 0, [company.id])],
        }
        if parent and 'parent_id' in Account._fields:
            vals['parent_id'] = parent.id
        return Account.create(vals)

    def _pl_balances(self, account_ids=None):
        self.ensure_one()
        where = "m.state = 'posted' AND l.company_id = %s AND l.date >= %s AND l.date <= %s"
        args = [self.env.company.id, self.date_from, self.date_to]
        if account_ids:
            where += " AND l.account_id = ANY(%s)"
            args.append(account_ids)
        else:
            where += " AND a.account_type = ANY(%s)"
            args.append(list(PL_TYPES))
        self.env.cr.execute(
            """
            SELECT l.account_id, SUM(l.balance)
              FROM account_move_line l
              JOIN account_move m ON m.id = l.move_id
              JOIN account_account a ON a.id = l.account_id
             WHERE %s
             GROUP BY l.account_id
            HAVING SUM(l.balance) <> 0
            """ % where, args)
        return self.env.cr.fetchall()

    # ------------------------------------------------------------------
    def action_preview(self):
        self.ensure_one()
        self.line_ids.unlink()
        if self.close_type == 'pl':
            rows = self._pl_balances()
            vals = []
            for account_id, balance in rows:
                account = self.env['account.account'].browse(account_id)
                vals.append((0, 0, {
                    'account_id': account.id,
                    'label': account.display_name,
                    # 结转方向：贷方余额（收入）用借方冲回；借方余额（成本费用）用贷方冲回
                    'debit': -balance if balance < 0 else 0.0,
                    'credit': balance if balance > 0 else 0.0,
                    'note': '结转%s' % ('收入' if balance < 0 else '成本费用'),
                }))
            self.write({'line_ids': vals})
        else:
            profit = self._profit_account()
            fy_start = self.date_to.replace(month=1, day=1)
            self.env.cr.execute(
                """
                SELECT COALESCE(SUM(l.balance), 0)
                  FROM account_move_line l
                  JOIN account_move m ON m.id = l.move_id
                 WHERE m.state = 'posted' AND l.company_id = %s
                   AND l.account_id = %s AND l.date >= %s AND l.date <= %s
                """, [self.env.company.id, profit.id, fy_start, self.date_to])
            balance = self.env.cr.fetchone()[0] or 0.0
            self.write({'line_ids': [(0, 0, {
                'account_id': profit.id, 'label': profit.display_name,
                'debit': balance if balance > 0 else 0.0,
                'credit': -balance if balance < 0 else 0.0,
                'note': '本年利润结转',
            })]})
        return {'type': 'ir.actions.act_window', 'res_model': 'cn.period.close',
                'res_id': self.id, 'view_mode': 'form', 'target': 'new'}

    def action_close(self):
        self.ensure_one()
        if not self.line_ids:
            self.action_preview()
        journal = self._get_journal()
        if self.close_type == 'pl':
            return self._close_pl(journal)
        return self._close_year(journal)

    def _close_pl(self, journal):
        profit = self._profit_account()
        lines = []
        total_dr = total_cr = 0.0
        for line in self.line_ids.filtered(lambda l: l.account_id.account_type in PL_TYPES):
            if not (line.debit or line.credit):
                continue
            total_dr += line.debit
            total_cr += line.credit
            lines.append((0, 0, {
                'account_id': line.account_id.id,
                'name': '结转本期损益',
                'debit': line.debit,
                'credit': line.credit,
            }))
        if not lines:
            raise UserError('本期没有需要结转的损益发生额。')
        diff = total_dr - total_cr          # >0 表示本期盈利，差额贷记本年利润
        lines.append((0, 0, {
            'account_id': profit.id,
            'name': '结转本期损益',
            'debit': -diff if diff < 0 else 0.0,
            'credit': diff if diff > 0 else 0.0,
        }))
        move = self.env['account.move'].create({
            'move_type': 'entry',
            'date': self.date_to,
            'journal_id': journal.id,
            'ref': '结转本期损益 %s' % self.date_to.strftime('%Y-%m'),
            'cn_voucher_word': '转',
            'line_ids': lines,
        })
        move.with_context(cn_skip_review=True).action_post()
        return self._open_move(move, '已生成结转损益凭证：%s' % (move.cn_voucher_label or move.name))

    def _close_year(self, journal):
        profit = self._profit_account()
        retained = self._retained_account()
        lines = []
        balance = 0.0
        for line in self.line_ids:
            balance += line.debit - line.credit
        if not balance:
            raise UserError('本年利润余额为 0，无需年结。')
        if balance > 0:
            lines = [
                (0, 0, {'account_id': profit.id, 'name': '年结转到利润分配', 'credit': balance}),
                (0, 0, {'account_id': retained.id, 'name': '年结转到利润分配', 'debit': balance}),
            ]
        else:
            lines = [
                (0, 0, {'account_id': profit.id, 'name': '年结转到利润分配', 'debit': -balance}),
                (0, 0, {'account_id': retained.id, 'name': '年结转到利润分配', 'credit': -balance}),
            ]
        move = self.env['account.move'].create({
            'move_type': 'entry',
            'date': self.date_to,
            'journal_id': journal.id,
            'ref': '年末结转本年利润 %s' % self.date_to.year,
            'cn_voucher_word': '转',
            'line_ids': lines,
        })
        move.with_context(cn_skip_review=True).action_post()
        return self._open_move(move, '已生成年度结转凭证：%s' % (move.cn_voucher_label or move.name))

    def _open_move(self, move, message):
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': move.id,
            'view_mode': 'form',
            'target': 'current',
            'context': {'default_move_type': 'entry'},
            'display_name': message,
        }


class CnPeriodCloseLine(models.TransientModel):
    _name = 'cn.period.close.line'
    _description = '期末结转预览行'

    wizard_id = fields.Many2one('cn.period.close', required=True, ondelete='cascade')
    account_id = fields.Many2one('account.account', string='科目', required=True)
    label = fields.Char(string='科目名称')
    debit = fields.Monetary(string='借方')
    credit = fields.Monetary(string='贷方')
    note = fields.Char(string='说明')
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)
