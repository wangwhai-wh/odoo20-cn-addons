# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError

TOLERANCE = 0.01

DOC_TYPES = [
    ('all', '全部'),
    ('stock', '库存出入库'),
    ('receipt', '收款单'),
    ('depreciation', '折旧凭证'),
]

STATE_LABEL = [
    ('matched', '已核对一致'),
    ('mismatch', '金额不符'),
    ('draft_move', '仅草稿凭证'),
    ('no_move', '未出凭证'),
]


def _r(x):
    """金额按分四舍五入，-0.0 归一为 0.0。"""
    return round(float(x or 0.0), 2) + 0.0


class CnReconcileWizard(models.TransientModel):
    _name = 'cn.reconcile.wizard'
    _description = '业务单据-凭证核对向导'

    company_id = fields.Many2one('res.company', string='公司', required=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id')
    date_from = fields.Date('期间起', required=True,
                            default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_to = fields.Date('期间止', required=True,
                          default=lambda self: fields.Date.context_today(self))
    doc_type = fields.Selection(DOC_TYPES, string='单据类型', default='all', required=True)
    include_unposted = fields.Boolean('包含草稿凭证', default=False)
    info = fields.Text('取数说明', compute='_compute_info')

    @api.depends('date_from', 'date_to', 'include_unposted')
    def _compute_info(self):
        for rec in self:
            scope = '含草稿凭证' if rec.include_unposted else '仅已记账凭证'
            rec.info = '核对口径：%s；金额容差 %.2f 元视为一致；库存单据金额取 move 估价，凭证金额取借方合计。' % (
                scope, TOLERANCE)

    # ------------------------------------------------------------------ 取数
    def _move_domain(self):
        states = ('posted', 'draft') if self.include_unposted else ('posted',)
        return [
            ('company_id', '=', self.company_id.id),
            ('move_id.state', 'in', list(states)),
        ]

    def _stock_rows(self):
        rows = []
        pickings = self.env['stock.picking'].search([
            ('company_id', '=', self.company_id.id),
            ('state', '!=', 'cancel'),
            ('date_done', '!=', False),
            ('date_done', '>=', fields.Datetime.to_datetime(self.date_from)),
            ('date_done', '<=', fields.Datetime.to_datetime(self.date_to)),
        ])
        for picking in pickings:
            moves = picking.move_ids
            if not moves:
                continue
            doc_amount = sum((m.value or 0.0) for m in moves)
            if abs(doc_amount) < TOLERANCE:
                doc_amount = sum(
                    (m.product_uom_qty or 0.0) * (m.price_unit or 0.0) for m in moves)
            lines = self.env['account.move.line'].search(
                [('stock_move_id', 'in', moves.ids)] + self._move_domain())
            moves_linked = lines.mapped('move_id')
            move_amount = _r(sum(lines.mapped('debit')))
            doc_amount = _r(doc_amount)
            diff = _r(doc_amount - move_amount)
            if not moves_linked:
                state = 'no_move'
            elif any(m.state == 'draft' for m in moves_linked) and not any(m.state == 'posted' for m in moves_linked):
                state = 'draft_move'
            elif abs(diff) <= TOLERANCE:
                state = 'matched'
            else:
                state = 'mismatch'
            rows.append({
                'doc_type': 'stock',
                'doc_name': picking.name or '',
                'partner': picking.partner_id.display_name or '',
                'date': (picking.date_done or fields.Datetime.now()).strftime('%Y-%m-%d'),
                'summary': picking.picking_type_id.name or '',
                'qty': sum(m.product_uom_qty or 0.0 for m in moves),
                'doc_amount': doc_amount,
                'move_name': ', '.join(moves_linked.mapped('cn_voucher_label') or moves_linked.mapped('name')),
                'move_id': moves_linked[:1].id,
                'move_amount': move_amount,
                'diff': diff,
                'state': state,
            })
        return rows

    def _receipt_rows(self):
        rows = []
        try:
            Receipt = self.env['cn.payment.receipt']
        except Exception:
            return rows
        receipts = Receipt.search([
            ('company_id', '=', self.company_id.id),
            ('state', '=', 'confirmed'),
            ('pay_date', '>=', fields.Datetime.to_datetime(self.date_from)),
            ('pay_date', '<=', fields.Datetime.to_datetime(self.date_to)),
        ])
        for rec in receipts:
            move = rec.move_id
            posted = move and move.state == 'posted'
            draft = move and move.state == 'draft'
            doc_amount = _r(rec.amount)
            move_amount = _r(sum(move.line_ids.mapped('debit'))) if move else 0.0
            diff = _r(doc_amount - move_amount)
            if not move:
                state = 'no_move'
            elif draft and not posted:
                state = 'draft_move'
            elif abs(diff) <= TOLERANCE:
                state = 'matched'
            else:
                state = 'mismatch'
            rows.append({
                'doc_type': 'receipt',
                'doc_name': rec.name or '',
                'partner': rec.partner_id.display_name or '',
                'date': (rec.pay_date or fields.Datetime.now()).strftime('%Y-%m-%d'),
                'summary': rec.channel_id.name or '',
                'qty': 1.0,
                'doc_amount': doc_amount,
                'move_name': (move.cn_voucher_label or move.name) if move else '',
                'move_id': move.id if move else False,
                'move_amount': move_amount,
                'diff': diff,
                'state': state,
            })
        return rows

    def _depreciation_rows(self):
        rows = []
        try:
            Line = self.env['account.asset.line']
        except Exception:
            return rows
        lines = Line.search([
            ('company_id', '=', self.company_id.id),
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
        ])
        for ln in lines:
            move = ln.move_id
            posted = move and move.state == 'posted'
            draft = move and move.state == 'draft'
            doc_amount = _r(ln.amount)
            move_amount = _r(sum(move.line_ids.mapped('debit'))) if move else 0.0
            diff = _r(doc_amount - move_amount)
            if not move:
                state = 'no_move'
            elif draft and not posted:
                state = 'draft_move'
            elif abs(diff) <= TOLERANCE:
                state = 'matched'
            else:
                state = 'mismatch'
            rows.append({
                'doc_type': 'depreciation',
                'doc_name': ln.asset_id.display_name or ln.asset_id.code or '',
                'partner': ln.asset_id.code or '',
                'date': ln.date.strftime('%Y-%m-%d') if ln.date else '',
                'summary': '本期折旧',
                'qty': 1.0,
                'doc_amount': doc_amount,
                'move_name': (move.cn_voucher_label or move.name) if move else '',
                'move_id': move.id if move else False,
                'move_amount': move_amount,
                'diff': diff,
                'state': state,
            })
        return rows

    def reconcile_rows(self):
        self.ensure_one()
        rows = []
        if self.doc_type in ('all', 'stock'):
            rows += self._stock_rows()
        if self.doc_type in ('all', 'receipt'):
            rows += self._receipt_rows()
        if self.doc_type in ('all', 'depreciation'):
            rows += self._depreciation_rows()
        rows.sort(key=lambda r: (r['date'], r['doc_name']))
        return rows

    def reconcile_summary(self):
        self.ensure_one()
        rows = self.reconcile_rows()
        summary = {
            'doc_count': len(rows),
            'matched': sum(1 for r in rows if r['state'] == 'matched'),
            'mismatch': sum(1 for r in rows if r['state'] == 'mismatch'),
            'draft': sum(1 for r in rows if r['state'] == 'draft_move'),
            'no_move': sum(1 for r in rows if r['state'] == 'no_move'),
            'doc_total': _r(sum(r['doc_amount'] for r in rows)),
            'move_total': _r(sum(r['move_amount'] for r in rows)),
            'diff_total': _r(sum(r['diff'] for r in rows)),
        }
        return summary

    def state_label(self, code):
        return dict(STATE_LABEL).get(code, code)

    def doc_type_label(self, code):
        return dict(DOC_TYPES).get(code, code)

    def action_open_report(self):
        self.ensure_one()
        if self.date_from > self.date_to:
            raise UserError(_('期间起不能晚于期间止。'))
        self.env['account.move.line'].flush_model()
        action = self.env.ref('cn_account_reconcile.action_report_cn_reconcile',
                               raise_if_not_found=False)
        if action:
            return action.report_action(self)
        return {
            'type': 'ir.actions.act_url',
            'url': '/report/html/cn_account_reconcile.report_cn_reconcile/%s' % self.id,
            'target': 'new',
        }
