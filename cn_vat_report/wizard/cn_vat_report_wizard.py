# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.safe_eval import safe_eval

RATE_BUCKETS = ('13', '9', '6', '5', '3', '1', '0', 'OTHER')
SALE_TYPES = ('out_invoice', 'out_refund', 'out_receipt')
PURCHASE_TYPES = ('in_invoice', 'in_refund', 'in_receipt')
# 一般纳税人：按适用税率计税的档位；简易计税为 5/3/1% 征收率
TAXABLE_BUCKETS = ('13', '9', '6', 'OTHER')
SIMPLE_BUCKETS = ('5', '3', '1')
EXEMPT_BUCKETS = ('0',)


def _r(x):
    """金额统一按分四舍五入（并把 -0.0 归一成 0.0），避免浮点尾差传到报表。"""
    return round(float(x or 0.0), 2) + 0.0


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
    open_unpaid = fields.Monetary('期初未缴税额（多缴为负）', currency_field='currency_id', default=0.0,
                                  help='主表第 25 行，上期第 32 行「期末未缴税额」结转到本期')
    paid = fields.Monetary('本期已缴税额', currency_field='currency_id', default=0.0,
                           help='主表第 27 行，本期实际入库的税款')
    include_unposted = fields.Boolean('包含未记账凭证', default=False)
    info = fields.Text('取数说明', compute='_compute_info')

    @api.depends('date_from', 'date_to', 'include_unposted', 'taxpayer')
    def _compute_info(self):
        for rec in self:
            scope = '全部凭证（含未记账）' if rec.include_unposted else '仅已记账凭证'
            tail = ('小规模纳税人：按征收率计「简易计税应纳税额」，进项不得抵扣（附表二不取数）。'
                    if rec.taxpayer == 'small' else
                    '一般纳税人：13/9/6/其他档位进「按适用税率」，5/3/1% 征收率进「简易计税」，0% 进免税。')
            rec.info = '取数范围：%s；%s税额行可在「增值税税种归类」里手工指定用途与档位。' % (scope, tail)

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
        if self.include_unposted:
            # 只放宽到草稿，已取消凭证不能进申报表
            move_domain.append(('state', 'in', ('posted', 'draft')))
        else:
            move_domain.append(('state', '=', 'posted'))
        moves = self.env['account.move'].search(move_domain)
        lines = moves.line_ids

        maps = self._cn_vat_tax_map()
        is_small = self.taxpayer == 'small'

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
            if is_small:
                # 小规模纳税人统一按征收率口径，不区分「按适用税率」
                if bucket == '0':
                    return 'exempt', '0'
                return 'simple', bucket
            if base_scope == 'sale':
                if bucket in ('5', '3', '1') and tax.amount_type == 'percent':
                    return 'simple', bucket
                return ('exempt', '0') if bucket == '0' else ('sale', bucket)
            if base_scope == 'purchase':
                return ('exempt', '0') if bucket == '0' else ('purchase', bucket)
            return 'sale', bucket

        def tax_bases(line):
            """一行挂多个税种时，按各税种实际计税依据分摊销售额；算不出就均分。"""
            taxes = line.tax_ids
            try:
                res = taxes.compute_all(
                    line.price_unit, line.currency_id, line.quantity,
                    line.product_id, line.partner_id or line.move_id.partner_id,
                    is_refund=False,
                )
                bases = {}
                for t in res.get('taxes', []):
                    bases[t['id']] = bases.get(t['id'], 0.0) + abs(t.get('base', 0.0) or 0.0)
                total = sum(bases.values())
                if total and len(bases) == len(taxes):
                    return {tid: v / total for tid, v in bases.items()}
            except Exception:
                pass
            return {t.id: 1.0 / len(taxes) for t in taxes}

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
                elif scope == 'purchase' and is_buy and not is_small:
                    # 小规模纳税人进项不得抵扣，附表二不体现
                    buys[bucket]['tax'] += amount
                continue

            # 计税依据行（带税的产品行）
            if not line.tax_ids:
                continue
            base_signed = -line.balance if is_sale else line.balance
            shares = tax_bases(line)
            for tax in line.tax_ids:
                scope, bucket = resolve(tax, move)
                if scope == 'transfer':
                    continue
                share = shares.get(tax.id, 1.0 / len(line.tax_ids))
                target = sales if is_sale else buys
                if is_sale and scope not in ('sale', 'simple', 'exempt'):
                    continue
                if is_buy and scope != 'purchase':
                    continue
                if is_buy and is_small:
                    continue
                target[bucket]['base'] += base_signed * share

        for b in RATE_BUCKETS:
            sales[b]['base'] = _r(sales[b]['base'])
            sales[b]['tax'] = _r(sales[b]['tax'])
            buys[b]['base'] = _r(buys[b]['base'])
            buys[b]['tax'] = _r(buys[b]['tax'])

        return {
            'sales': sales,
            'purchases': buys,
            'transfer': _r(transfer_total + (self.manual_transfer or 0.0)),
            'small': is_small,
            'move_count': len(moves),
        }

    # ------------------------------------------------------------- 主表数值
    def _cn_vat_values(self):
        self.ensure_one()
        data = self._cn_vat_data()
        sales, buys = data['sales'], data['purchases']
        is_small = data['small']

        def total_bucket(store, buckets):
            return (sum(store[b]['base'] for b in buckets),
                    sum(store[b]['tax'] for b in buckets))

        taxable_buckets = () if is_small else TAXABLE_BUCKETS
        simple_buckets = (('13', '9', '6') + SIMPLE_BUCKETS + ('OTHER',)) if is_small else SIMPLE_BUCKETS

        sales_taxable, output_tax = total_bucket(sales, taxable_buckets)
        sales_simple, simple_tax = total_bucket(sales, simple_buckets)
        sales_exempt, _x = total_bucket(sales, EXEMPT_BUCKETS)
        input_tax = 0.0 if is_small else sum(buys[b]['tax'] for b in RATE_BUCKETS)

        values = {
            'SALES_TAXABLE': _r(sales_taxable),
            'SALES_SIMPLE': _r(sales_simple),
            'SALES_EXEMPT': _r(sales_exempt),
            'OUTPUT_TAX': _r(output_tax),
            'INPUT_TAX': _r(input_tax),
            'PRIOR_CREDIT': _r(self.prior_credit),
            'INPUT_TRANSFER': _r(data['transfer']),
            'REFUND': 0.0,
            'SIMPLE_TAX': _r(simple_tax),
            'OPEN_UNPAID': _r(self.open_unpaid),
            'PAID': _r(self.paid),
        }
        values['DEDUCT_TOTAL'] = _r(values['INPUT_TAX'] + values['PRIOR_CREDIT']
                                    - values['INPUT_TRANSFER'] - values['REFUND'])
        values['ACTUAL_DEDUCT'] = _r(min(values['DEDUCT_TOTAL'], values['OUTPUT_TAX']))
        values['PAYABLE'] = _r(values['OUTPUT_TAX'] - values['ACTUAL_DEDUCT'])
        values['CLOSING_CREDIT'] = _r(values['DEDUCT_TOTAL'] - values['ACTUAL_DEDUCT'])
        values['PAYABLE_TOTAL'] = _r(values['PAYABLE'] + values['SIMPLE_TAX'])
        values['CLOSE_UNPAID'] = _r(values['PAYABLE_TOTAL'] + values['OPEN_UNPAID']
                                    - values['PAID'])

        # 行定义里写了公式的，用公式覆盖（支持引用上面这些代码）
        for line in self.env['cn.vat.line'].search([('section', '=', 'main'), ('formula', '!=', False)]):
            try:
                values[line.code] = _r(safe_eval(line.formula, dict(values)))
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
        if data['small']:
            simple_tax = sum(sales[b]['tax'] for b in ('13', '9', '6', '5', '3', '1', 'OTHER'))
            return [
                {'name': '附表一 征收率档位税额合计 − 主表第 21 行',
                 'value': _r(simple_tax), 'expect': _r(values['SIMPLE_TAX']),
                 'diff': _r(simple_tax - values['SIMPLE_TAX'])},
                {'name': '小规模纳税人进项税额（应为 0.00）',
                 'value': 0.0, 'expect': 0.0, 'diff': 0.0},
            ]
        general_tax = sum(sales[b]['tax'] for b in TAXABLE_BUCKETS)
        input_tax = sum(buys[b]['tax'] for b in RATE_BUCKETS)
        return [
            {'name': '附表一 一般计税档位销项税额合计 − 主表第 11 行',
             'value': _r(general_tax), 'expect': _r(values['OUTPUT_TAX']),
             'diff': _r(general_tax - values['OUTPUT_TAX'])},
            {'name': '附表二 进项税额合计 − 主表第 12 行',
             'value': _r(input_tax), 'expect': _r(values['INPUT_TAX']),
             'diff': _r(input_tax - values['INPUT_TAX'])},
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
