# -*- coding: utf-8 -*-
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import UserError

COUNT_TYPE_LABEL = {
    'monthly': '月度盘点',
    'quarterly': '季度盘点',
    'half_year': '半年盘点',
    'ad_hoc': '临时盘点',
}

DIFF_REASON = [
    ('none', '账实相符'),
    ('count_error', '点数错误'),
    ('unrecorded_in', '入库未记账'),
    ('unrecorded_out', '出库未记账'),
    ('damaged', '破损/残次'),
    ('lost', '丢失/被盗'),
    ('misplace', '库位放错'),
    ('other', '其他（备注说明）'),
]


class CnStockCountPlan(models.Model):
    _name = 'cn.stock.count.plan'
    _description = '仓库盘点计划'
    _order = 'date_start desc, id desc'
    _inherit = ['mail.thread']

    name = fields.Char('盘点单号', default='新建', copy=False, readonly=True)
    count_type = fields.Selection([
        ('monthly', '月度盘点'),
        ('quarterly', '季度盘点'),
        ('half_year', '半年盘点'),
        ('ad_hoc', '临时盘点'),
    ], string='盘点类型', required=True, default='monthly', tracking=True)
    date_start = fields.Date('盘点期间起', required=True,
                             default=fields.Date.context_today, tracking=True)
    date_end = fields.Date('盘点期间止', required=True,
                           default=fields.Date.context_today, tracking=True)
    warehouse_ids = fields.Many2many('stock.warehouse', string='盘点仓库', required=True)
    location_ids = fields.Many2many(
        'stock.location', string='指定库位',
        domain=[('usage', '=', 'internal')],
        help='留空则盘所选仓库下全部内部库位；填写后只盘这些库位')
    counter_id = fields.Many2one('res.users', string='盘点人', required=True,
                                 default=lambda self: self.env.user, tracking=True)
    reviewer_id = fields.Many2one('res.users', string='复核人', required=True,
                                  default=lambda self: self.env.user, tracking=True)
    review_date = fields.Datetime('复核时间', readonly=True)
    state = fields.Selection([
        ('draft', '草稿'),
        ('counting', '盘点中'),
        ('review', '待复核'),
        ('recheck', '复核退回'),
        ('done', '已复核'),
        ('cancel', '已取消'),
    ], string='状态', default='draft', tracking=True, copy=False)
    line_ids = fields.One2many('cn.stock.count.line', 'plan_id', string='盘点明细')
    line_count = fields.Integer('明细行数', compute='_compute_stat', store=True)
    diff_count = fields.Integer('差异行数', compute='_compute_stat', store=True)
    diff_amount = fields.Float('差异金额', compute='_compute_stat', store=True,
                               digits='Product Price')
    note = fields.Text('说明')

    @api.depends('line_ids', 'line_ids.diff_qty', 'line_ids.diff_amount')
    def _compute_stat(self):
        for plan in self:
            plan.line_count = len(plan.line_ids)
            diff_lines = plan.line_ids.filtered(lambda l: abs(l.diff_qty) > 0.0001)
            plan.diff_count = len(diff_lines)
            plan.diff_amount = sum(diff_lines.mapped('diff_amount'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == '新建':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'cn.stock.count.plan') or '新建'
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # 库位范围 / 生成明细
    # ------------------------------------------------------------------
    def _get_locations(self):
        self.ensure_one()
        if self.location_ids:
            return self.location_ids
        return self.env['stock.location'].search([
            ('usage', '=', 'internal'),
            ('warehouse_id', 'in', self.warehouse_ids.ids),
        ])

    def action_generate_lines(self):
        Quant = self.env['stock.quant']
        Line = self.env['cn.stock.count.line']
        for plan in self:
            if plan.state not in ('draft', 'counting'):
                raise UserError('只有草稿或盘点中的单据可以生成明细。')
            plan.line_ids.unlink()
            locations = plan._get_locations()
            if not locations:
                raise UserError('所选仓库下没有内部库位，请检查盘点范围。')
            quants = Quant.search([
                ('location_id', 'in', locations.ids),
                ('product_id', '!=', False),
                ('quantity', '!=', 0),
            ], order='location_id, product_id')
            vals_list = []
            for quant in quants:
                vals_list.append({
                    'plan_id': plan.id,
                    'location_id': quant.location_id.id,
                    'product_id': quant.product_id.id,
                    'lot_id': quant.lot_id.id,
                    'theoretical_qty': quant.quantity,
                    'counted_qty': quant.quantity,
                    'review_qty': quant.quantity,
                })
            if vals_list:
                Line.create(vals_list)
            plan.state = 'counting'
            plan.message_post(body='已按 %s 个库位生成 %s 行账面明细。' % (
                len(locations), len(vals_list)))
        return True

    # ------------------------------------------------------------------
    # 复核校验
    # ------------------------------------------------------------------
    def action_submit_review(self):
        for plan in self:
            if plan.state not in ('counting', 'recheck'):
                raise UserError('只有盘点中或复核退回的单据可以提交复核。')
            if plan.counter_id == plan.reviewer_id:
                raise UserError('盘点人与复核人不能是同一人，请指定独立复核人后再提交。')
            no_reason = plan.line_ids.filtered(
                lambda l: abs(l.diff_qty) > 0.0001 and l.diff_reason == 'none')
            if no_reason:
                raise UserError('以下 %s 行存在差异但未选择差异原因：\n%s' % (
                    len(no_reason),
                    '\n'.join('%s / %s：差异 %s' % (
                        l.location_id.display_name, l.product_id.display_name,
                        l.diff_qty) for l in no_reason[:10])))
            plan.state = 'review'
            plan.message_post(body='%s 提交复核，待 %s 复核。' % (
                plan.counter_id.name, plan.reviewer_id.name))
        return True

    def action_approve(self):
        Line = self.env['cn.stock.count.line']
        for plan in self:
            if plan.state != 'review':
                raise UserError('只有待复核的单据可以复核通过。')
            if (plan.reviewer_id != self.env.user
                    and not (self.env.su or self.env.user.has_group('base.group_system'))):
                raise UserError('当前用户不是该单的复核人（%s），不能复核。'
                                % plan.reviewer_id.name)
            mismatch = plan.line_ids.filtered(
                lambda l: abs((l.review_qty or 0.0) - (l.counted_qty or 0.0)) > 0.0001)
            if mismatch:
                plan.state = 'recheck'
                raise UserError(
                    '复核数与盘点数不一致，已退回重盘：\n%s' % '\n'.join(
                        '%s / %s：盘点 %s，复核 %s' % (
                            l.location_id.display_name, l.product_id.display_name,
                            l.counted_qty, l.review_qty) for l in mismatch[:10]))
            plan._apply_count_adjustment()
            plan.write({'state': 'done', 'review_date': fields.Datetime.now()})
            plan.message_post(body='复核通过，差异已按复核数调整库存。')
        return True

    def action_reject(self):
        for plan in self:
            if plan.state != 'review':
                raise UserError('只有待复核的单据可以退回。')
            plan.state = 'recheck'
            plan.message_post(body='复核退回，请重新盘点后再次提交。')
        return True

    def action_cancel(self):
        for plan in self:
            if plan.state == 'done':
                raise UserError('已复核完成的盘点单不能取消。')
            plan.state = 'cancel'
        return True

    def action_reset_draft(self):
        for plan in self:
            if plan.state == 'done':
                raise UserError('已复核完成的盘点单不能重置。')
            plan.state = 'draft'
        return True

    def _apply_count_adjustment(self):
        """按复核数落库存调整：走 stock.quant 盘点口径，保留盘点日期。"""
        self.ensure_one()
        Quant = self.env['stock.quant'].with_context(inventory_mode=True)
        for line in self.line_ids:
            target = line.review_qty or 0.0
            if abs(target - line.theoretical_qty) < 0.0001:
                continue
            domain = [
                ('location_id', '=', line.location_id.id),
                ('product_id', '=', line.product_id.id),
                ('lot_id', '=', line.lot_id.id or False),
            ]
            quant = Quant.search(domain, limit=1)
            if not quant:
                quant = Quant.create({
                    'location_id': line.location_id.id,
                    'product_id': line.product_id.id,
                    'lot_id': line.lot_id.id or False,
                    'inventory_quantity': target,
                })
            quant.write({
                'inventory_quantity': target,
                'inventory_quantity_set': True,
            })
            quant.action_apply_inventory()

    # ------------------------------------------------------------------
    # 周期自动开单（cron 每日调用）
    # ------------------------------------------------------------------
    @api.model
    def _cron_generate_due_plans(self):
        """月/季/半年三类按期开草稿单；当期已存在同类型单则跳过。"""
        today = date.today()
        period = {
            'monthly': (today.replace(day=1),
                        date(today.year + (today.month == 12),
                             1 if today.month == 12 else today.month + 1, 1)),
            'quarterly': self._quarter_bounds(today),
            'half_year': self._half_year_bounds(today),
        }
        counters = self.env['res.users'].search([('share', '=', False)], limit=2)
        if len(counters) < 2:
            return True
        for count_type, (start, end) in period.items():
            exists = self.search_count([
                ('count_type', '=', count_type),
                ('date_start', '=', start),
            ])
            if exists:
                continue
            self.create({
                'count_type': count_type,
                'date_start': start,
                'date_end': end,
                'warehouse_ids': [(6, 0, self.env['stock.warehouse'].search([]).ids)],
                'counter_id': counters[0].id,
                'reviewer_id': counters[1].id,
                'note': '按月/季/半年周期自动生成，待盘点人开单。',
            })
        return True

    @api.model
    def _quarter_bounds(self, day):
        q = (day.month - 1) // 3
        start = date(day.year, q * 3 + 1, 1)
        if q == 3:
            end = date(day.year + 1, 1, 1)
        else:
            end = date(day.year, q * 3 + 4, 1)
        return start, end

    @api.model
    def _half_year_bounds(self, day):
        if day.month <= 6:
            return date(day.year, 1, 1), date(day.year, 7, 1)
        return date(day.year, 7, 1), date(day.year + 1, 1, 1)


class CnStockCountLine(models.Model):
    _name = 'cn.stock.count.line'
    _description = '盘点明细'
    _order = 'plan_id, location_id, product_id'

    plan_id = fields.Many2one('cn.stock.count.plan', string='盘点单',
                              required=True, ondelete='cascade')
    location_id = fields.Many2one('stock.location', string='库位', required=True)
    product_id = fields.Many2one('product.product', string='产品', required=True)
    lot_id = fields.Many2one('stock.lot', string='批次/序列号')
    uom_id = fields.Many2one(related='product_id.uom_id', string='单位', store=True)
    theoretical_qty = fields.Float('账面数量', digits='Product Unit of Measure')
    counted_qty = fields.Float('盘点数量', digits='Product Unit of Measure')
    review_qty = fields.Float('复核数量', digits='Product Unit of Measure')
    diff_qty = fields.Float('盘点差异', compute='_compute_diff', store=True,
                            digits='Product Unit of Measure')
    review_diff_qty = fields.Float('复核差异', compute='_compute_diff', store=True,
                                   digits='Product Unit of Measure')
    diff_reason = fields.Selection(DIFF_REASON, string='差异原因', default='none')
    diff_amount = fields.Float('差异金额', compute='_compute_diff', store=True,
                               digits='Product Price')
    remark = fields.Char('备注')

    @api.depends('theoretical_qty', 'counted_qty', 'review_qty', 'product_id')
    def _compute_diff(self):
        for line in self:
            line.diff_qty = (line.counted_qty or 0.0) - (line.theoretical_qty or 0.0)
            line.review_diff_qty = (line.review_qty or 0.0) - (line.theoretical_qty or 0.0)
            price = line.product_id.standard_price or 0.0
            line.diff_amount = line.diff_qty * price
