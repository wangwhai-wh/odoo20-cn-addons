# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

CN_DIGITS = '零壹贰叁肆伍陆柒捌玖'
CN_UNITS = ('', '拾', '佰', '仟')
CN_SECTIONS = ('', '万', '亿', '万亿')


def amount_to_chinese(amount):
    """金额转中文大写，例：1234.56 -> 壹仟贰佰叁拾肆元伍角陆分"""
    try:
        amount = round(float(amount or 0.0), 2)
    except (TypeError, ValueError):
        return ''
    if abs(amount) >= 10 ** 16:
        return ''
    prefix = '负' if amount < 0 else ''
    amount = abs(amount)
    integer = int(amount)
    cents = int(round((amount - integer) * 100))
    jiao, fen = divmod(cents, 10)

    if integer == 0:
        int_words = '零'
    else:
        groups = []
        value = integer
        while value:
            groups.append(value % 10000)
            value //= 10000
        parts = []
        for idx in range(len(groups) - 1, -1, -1):
            group = groups[idx]
            if group == 0:
                continue
            words = ''
            zero_flag = False
            for pos in range(3, -1, -1):
                digit = (group // (10 ** pos)) % 10
                if digit == 0:
                    zero_flag = bool(words)
                    continue
                if zero_flag:
                    words += '零'
                    zero_flag = False
                words += CN_DIGITS[digit] + CN_UNITS[pos]
            parts.append(words + CN_SECTIONS[idx])
        int_words = ''.join(parts) or '零'

    text = prefix + int_words + '元'
    if jiao:
        text += CN_DIGITS[jiao] + '角'
    elif fen and integer:
        text += '零'
    if fen:
        text += CN_DIGITS[fen] + '分'
    elif not jiao:
        text += '整'
    return text


class AccountMove(models.Model):
    _inherit = 'account.move'

    cn_voucher_word = fields.Selection(
        selection=[('记', '记'), ('收', '收'), ('付', '付'), ('转', '转')],
        string='凭证字', default='记', required=True,
    )
    cn_voucher_no = fields.Integer(string='凭证号', copy=False, help='同一凭证字、同一年度内连续编号')
    cn_voucher_label = fields.Char(
        string='凭证字号', compute='_compute_cn_voucher_label', store=True,
    )
    cn_attachment_count = fields.Integer(string='附件张数', default=0, copy=False)
    cn_prepared_by = fields.Many2one(
        'res.users', string='制单人', default=lambda self: self.env.user, copy=False,
    )
    cn_reviewed_by = fields.Many2one('res.users', string='审核人', copy=False, readonly=True)
    cn_review_date = fields.Datetime(string='审核时间', copy=False, readonly=True)
    cn_posted_by = fields.Many2one('res.users', string='记账人', copy=False, readonly=True)
    cn_review_state = fields.Selection(
        selection=[('draft', '待审核'), ('reviewed', '已审核')],
        string='审核状态', compute='_compute_cn_review_state', store=True,
    )

    @api.depends('cn_voucher_word', 'cn_voucher_no')
    def _compute_cn_voucher_label(self):
        for move in self:
            if move.cn_voucher_no:
                move.cn_voucher_label = '%s-%04d' % (move.cn_voucher_word or '记', move.cn_voucher_no)
            else:
                move.cn_voucher_label = ''

    @api.depends('cn_reviewed_by')
    def _compute_cn_review_state(self):
        for move in self:
            move.cn_review_state = 'reviewed' if move.cn_reviewed_by else 'draft'

    # ------------------------------------------------------------------
    # 凭证号
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        for move in moves.filtered(
                lambda m: m.move_type == 'entry' and m.state == 'draft' and not m.cn_voucher_no):
            move._cn_assign_voucher_no()
        return moves

    def _cn_assign_voucher_no(self):
        self.ensure_one()
        if self.cn_voucher_no:
            return self.cn_voucher_no
        self.env.cr.execute(
            """
            SELECT COALESCE(MAX(cn_voucher_no), 0)
              FROM account_move
             WHERE company_id = %s
               AND cn_voucher_word = %s
               AND date_trunc('year', date) = date_trunc('year', %s::date)
            """,
            (self.company_id.id, self.cn_voucher_word or '记', self.date or fields.Date.context_today(self)),
        )
        last = self.env.cr.fetchone()[0] or 0
        self.write({'cn_voucher_no': last + 1})
        return last + 1

    @api.constrains('cn_voucher_no', 'cn_voucher_word', 'date', 'company_id')
    def _check_cn_voucher_unique(self):
        for move in self.filtered('cn_voucher_no'):
            duplicate = self.search_count([
                ('id', '!=', move.id),
                ('company_id', '=', move.company_id.id),
                ('cn_voucher_word', '=', move.cn_voucher_word),
                ('cn_voucher_no', '=', move.cn_voucher_no),
                ('date', '>=', move.date.replace(month=1, day=1) if move.date else False),
                ('date', '<=', move.date.replace(month=12, day=31) if move.date else False),
            ])
            if duplicate:
                raise ValidationError('凭证号 %s 在本年度重复，请重新编号。' % move.cn_voucher_label)

    # ------------------------------------------------------------------
    # 审核
    # ------------------------------------------------------------------
    def action_cn_review(self):
        for move in self:
            if move.state != 'draft':
                raise UserError('已记账的凭证不能重复审核。')
            if move.cn_reviewed_by:
                continue
            if move.cn_prepared_by and move.cn_prepared_by == self.env.user \
                    and self.env.company.cn_require_voucher_review:
                raise UserError('制单人不能审核自己编制的凭证，请由他人审核。')
            move.write({
                'cn_reviewed_by': self.env.user.id,
                'cn_review_date': fields.Datetime.now(),
            })
        return True

    def action_cn_unreview(self):
        for move in self:
            if move.state != 'draft':
                raise UserError('已记账的凭证不能取消审核。')
            move.write({'cn_reviewed_by': False, 'cn_review_date': False})
        return True

    # ------------------------------------------------------------------
    # 记账
    # ------------------------------------------------------------------
    def action_post(self):
        for move in self:
            if move.move_type == 'entry' and move.state == 'draft' and not move.cn_voucher_no:
                move._cn_assign_voucher_no()
        if self.env.company.cn_require_voucher_review and not self.env.context.get('cn_skip_review'):
            pending = self.filtered(lambda m: m.move_type == 'entry' and m.state == 'draft' and not m.cn_reviewed_by)
            if pending:
                raise UserError('以下凭证尚未审核，不能记账：%s'
                                % '、'.join(pending.mapped('cn_voucher_label') or ['新凭证']))
        result = super().action_post()
        for move in self:
            if move.state == 'posted' and not move.cn_posted_by:
                move.cn_posted_by = self.env.user
        return result

    # ------------------------------------------------------------------
    # 打印辅助
    # ------------------------------------------------------------------
    def _cn_amount_in_words(self):
        self.ensure_one()
        return amount_to_chinese(sum(self.line_ids.mapped('debit')))

    def _cn_total_debit(self):
        self.ensure_one()
        return '{:,.2f}'.format(sum(self.line_ids.mapped('debit')))

    def _cn_total_credit(self):
        self.ensure_one()
        return '{:,.2f}'.format(sum(self.line_ids.mapped('credit')))

    def _cn_attachments(self):
        self.ensure_one()
        return self.cn_attachment_count or len(self.attachment_ids)

    def _cn_report_lines(self):
        self.ensure_one()
        return self.line_ids.filtered(lambda l: l.display_type not in ('line_section', 'line_note'))
