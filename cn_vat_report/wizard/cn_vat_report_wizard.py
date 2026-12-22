# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.safe_eval import safe_eval

RATE_BUCKETS = ('13', '9', '6', '5', '3', '1', '0', 'OTHER')
SALE_TYPES = ('out_invoice', 'out_refund', 'out_receipt')
PURCHASE_TYPES = ('in_invoice', 'in_refund', 'in_receipt')


def bucket_from_rate(rate):
    """把税额百分比归到档位：13 / 9 / 6 / 5 / 3 / 1 / 0 / OTHER。"""
    r = round(abs(float(rate or 0.0)), 2)
    for b in ('13', '9', '6', '5', '3', '1'):
        if abs(r - float(b)) < 0.01:
            return b
    return '0' if r == 0.0 else 'OTHER'


class CnVatReportWizard(models.TransientModel):
    _name = 'cn.vat.report.wizard'
    _description = '增值税申报表'

    company_id = fields.Many2one('res.company', string='公司', required=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id')
    date_from = fields.Date('所属期起', required=True,
                            default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_to = fields.Date('所属期止', required=True,
                          default=lambda self: fields.Date.context_today(self))
    taxpayer = fields.Selection([
        ('general', '一般纳税人'),
        ('small', '小规模纳税人'),
    ], string='纳税人类型', default='general', required=True)
    prior_credit = fields.Monetary('上期留抵税额', currency_field='currency_id', default=0.0,
                                   help='上期主表第 20 行期末留抵税额，手工带入')
    manual_transfer = fields.Monetary('进项税额转出（手工）', currency_field='currency_id', default=0.0,
                                      help='除税种归类为「进项税额转出」以外的转出金额')
    include_unposted = fields.Boolean('包含未记账凭证', default=False)
    info = fields.Text('取数说明', compute='_compute_info')

    @api.depends('date_from', 'date_to', 'include_unposted')
    def _compute_info(self):
        for rec in self:
            scope = '全部凭证（含未记账）' if rec.include_unposted else '仅已记账凭证'
            rec.info = '取数范围：%s；税额行按 account.tax 的税率与销项/进项方向自动分档，可在「增值税税种归类」里手工指定。' % scope

    # ------------------------------------------------------------------ 取数
    def _cn_vat_tax_map(self):
        """{tax_id: (scope, bucket)}，未配置的按税种自身属性推断。"""
        res = {}
        for m in self.env['cn.vat.tax.map'].search([]):
            bucket = (m.bucket or '').strip() or bucket_from_rate(m.tax_id.amount)
            if bucket == '免税':
                bucket = '0'
            res[m.tax_id.id] = (m.scope, bucket)
        return res

    def _cn_vat_data(self):
        self.ensure_one()
        move_domain = [
            ('company_id', '=', self.company_id.id),
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
        ]
        if not self.include_unposted:
            move_domain.append(('state', '=', 'posted'))
        moves = self.env['account.move'].search(move_domain)
        lines = moves.line_ids

        maps = self._cn_vat_tax_map()

        def resolve(tax, move):
            """返回 (用途, 档位)。用途：sale / simple / purchase / transfer / exempt。"""
            if tax.id in maps:
                scope, bucket = maps[tax.id]
                if scope == 'transfer':
                    return 'transfer', bucket
                if scope == 'exempt':
                    return 'exempt', '0'
                if scope == 'simple':
                    return 'simple', bucket
                return scope, bucket
            bucket = bucket_from_rate(tax.amount)
            base_scope = tax.type_tax_use  # sale / purchase / none
            if base_scope == 'sale':
                if bucket in ('5', '3') and tax.amount_type == 'percent':
                    return 'simple', bucket
                return ('exempt', '0') if bucket == '0' else ('sale', bucket)
            if base_scope == 'purchase':
                return ('exempt', '0') if bucket == '0' else ('purchase', bucket)
            return 'sale', bucket

        sales = {b: {'base': 0.0, 'tax': 0.0} for b in RATE_BUCKETS}
        buys = {b: {'base': 0.0, 'tax': 0.0} for b in RATE_BUCKETS}
        transfer_total = 0.0

        for line in lines:
            move = line.move_id
            is_sale = move.move_type in SALE_TYPES
            is_buy = move.move_type in PURCHASE_TYPES
            if not (is_sale or is_buy):
                # 其他凭证只认「进项税额转出」配置
                if line.tax_line_id and line.tax_line_id.id in maps and maps[line.tax_line_id.id][0] == 'transfer':
                    transfer_total += abs(line.balance)
                continue

            if line.tax_line_id:
                tax = line.tax_line_id
                scope, bucket = resolve(tax, move)
                amount = -line.balance if is_sale else line.balance
                if scope == 'transfer':
                    transfer_total += abs(line.balance)
                elif scope in ('sale', 'simple', 'exempt') and is_sale:
                    sales[bucket]['tax'] += amount
                elif scope == 'purchase' and is_buy:
                    buys[bucket]['tax'] += amount
                continue

            # 计税依据行（带税的产品行）
            if not line.tax_ids:
                continue
            base_signed = -line.balance if is_sale else line.balance
            taxes = line.tax_ids
            weight = sum(abs(t.amount) for t in taxes if t.amount_type == 'percent')
            for tax in taxes:
                scope, bucket = resolve(tax, move)
                if scope == 'transfer':
                    continue
                share = (abs(tax.amount) / weight) if weight else 1.0 / len(taxes)
                target = sales if is_sale else buys
                if is_sale and scope not in ('sale', 'simple', 'exempt'):
                    continue
                if is_buy and scope != 'purchase':
                    continue
                target[bucket]['base'] += base_signed * share

        return {
            'sales': sales,
            'purchases': buys,
            'transfer': transfer_total + (self.manual_transfer or 0.0),
        }

    # ------------------------------------------------------------- 主表数值
    def _cn_vat_values(self):
        self.ensure_one()
        data = self._cn_vat_data()
        sales, buys = data['sales'], data['purchases']

        def total_bucket(store, buckets):
            return sum(store[b]['base'] for b in buckets), sum(store[b]['tax'] for b in buckets)

        taxable_buckets = ('13', '9', '6', '1', 'OTHER')
        simple_buckets = ('5', '3')

        sales_taxable, output_tax = total_bucket(sales, taxable_buckets)
        sales_simple, simple_tax = total_bucket(sales, simple_buckets)
        sales_exempt, _x = total_bucket(sales, ('0',))
        input_tax = sum(buys[b]['tax'] for b in RATE_BUCKETS)

        values = {
            'SALES_TAXABLE': sales_taxable,
            'SALES_SIMPLE': sales_simple,
            'SALES_EXEMPT': sales_exempt,
            'OUTPUT_TAX': output_tax,
            'INPUT_TAX': input_tax,
            'PRIOR_CREDIT': self.prior_credit or 0.0,
            'INPUT_TRANSFER': data['transfer'],
            'REFUND': 0.0,
            'SIMPLE_TAX': simple_tax,
            'OPEN_UNPAID': 0.0,
            'PAID': 0.0,
        }
        values['DEDUCT_TOTAL'] = (values['INPUT_TAX'] + values['PRIOR_CREDIT']
                                  - values['INPUT_TRANSFER'] - values['REFUND'])
        values['ACTUAL_DEDUCT'] = min(values['DEDUCT_TOTAL'], values['OUTPUT_TAX'])
        values['PAYABLE'] = values['OUTPUT_TAX'] - values['ACTUAL_DEDUCT']
        values['CLOSING_CREDIT'] = values['DEDUCT_TOTAL'] - values['ACTUAL_DEDUCT']
        values['PAYABLE_TOTAL'] = values['PAYABLE'] + values['SIMPLE_TAX']
        values['CLOSE_UNPAID'] = (values['PAYABLE_TOTAL'] + values['OPEN_UNPAID']
                                  - values['PAID'])

        # 行定义里写了公式的，用公式覆盖（支持引用上面这些代码）
        for line in self.env['cn.vat.line'].search([('section', '=', 'main'), ('formula', '!=', False)]):
            try:
                values[line.code] = safe_eval(line.formula, dict(values))
            except Exception:
                continue
        return values

    # ---------------------------------------------------------- QWeb 用数据
    def cn_vat_rows(self, section='main'):
        """主表 / 附表的行（附表返回 base + tax 两列）。"""
        self.ensure_one()
        data = self._cn_vat_data()
        values = self._cn_vat_values()
        rows = []
        lines = self.env['cn.vat.line'].search([('section', '=', section)])
        for line in lines:
            row = {
                'code': line.code,
                'name': line.name,
                'column_no': line.column_no or '',
                'bold': line.bold,
                'line_type': line.line_type,
                'bucket': line.bucket or '',
                'note': line.note or '',
            }
            if section == 'main':
                row['value'] = values.get(line.code, 0.0)
            else:
                store = data['sales'] if section == 'a1' else data['purchases']
                b = (line.bucket or '').strip()
                if b in ('ALL', ''):
                    keys = RATE_BUCKETS
                elif b == 'TAXABLE':
                    keys = ('13', '9', '6', '1', 'OTHER')
                elif b == 'SIMPLE':
                    keys = ('5', '3')
                else:
                    keys = (b,)
                row['base'] = sum(store[k]['base'] for k in keys)
                row['tax'] = sum(store[k]['tax'] for k in keys)
            rows.append(row)
        return rows

    def cn_vat_checks(self):
        """自检行：附表与主表对应行的差异。"""
        self.ensure_one()
        values = self._cn_vat_values()
        data = self._cn_vat_data()
        sales, buys = data['sales'], data['purchases']
        general_tax = sum(sales[b]['tax'] for b in ('13', '9', '6', '1', 'OTHER'))
        input_tax = sum(buys[b]['tax'] for b in RATE_BUCKETS)
        return [
            {'name': '附表一 一般计税档位销项税额合计 − 主表第 11 行',
             'value': general_tax, 'expect': values['OUTPUT_TAX'],
             'diff': general_tax - values['OUTPUT_TAX']},
            {'name': '附表二 进项税额合计 − 主表第 12 行',
             'value': input_tax, 'expect': values['INPUT_TAX'],
             'diff': input_tax - values['INPUT_TAX']},
        ]

    # ------------------------------------------------------------------ 动作
    def action_open_report(self):
        self.ensure_one()
        if not self.date_from or not self.date_to:
            raise UserError(_('请先填写所属期起止日期。'))
        if self.date_from > self.date_to:
            raise UserError(_('所属期起不能晚于所属期止。'))
        self.env['cn.vat.line'].flush_model()
        action = self.env.ref('cn_vat_report.action_report_cn_vat', raise_if_not_found=False)
        if action:
            return action.report_action(self)
        return {
            'type': 'ir.actions.act_url',
            'url': '/report/html/cn_vat_report.report_cn_vat/%s' % self.id,
            'target': 'new',
        }
