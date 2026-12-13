# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class DoubaoReconcileRun(models.Model):
    _name = 'doubao.reconcile.run'
    _description = '自动对账批次'
    _inherit = ['mail.thread']
    _order = 'create_date desc, id desc'

    name = fields.Char('批次号', default=lambda self: self.env['ir.sequence'].next_by_code('doubao.reconcile.run') or '/', readonly=True, copy=False)
    rule_id = fields.Many2one('doubao.reconcile.rule', '对账规则', required=True, ondelete='cascade')
    code = fields.Selection(related='rule_id.code', store=True, string='对账类型')
    date_from = fields.Date('起始日期', required=True)
    date_to = fields.Date('截止日期', required=True)
    state = fields.Selection([
        ('draft', '待执行'),
        ('done', '已完成'),
        ('failed', '执行失败'),
    ], default='draft', string='状态', copy=False)
    checked_count = fields.Integer('检查单据数', readonly=True, copy=False)
    issue_count = fields.Integer('差异条数', readonly=True, copy=False)
    critical_count = fields.Integer('严重差异', readonly=True, copy=False)
    diff_amount_total = fields.Monetary('差异金额合计', currency_field='currency_id', readonly=True, copy=False)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id')
    company_id = fields.Many2one('res.company', '公司', default=lambda self: self.env.company)
    user_id = fields.Many2one('res.users', '执行人', default=lambda self: self.env.user, readonly=True)
    summary = fields.Text('AI 对账结论')
    line_ids = fields.One2many('doubao.reconcile.line', 'run_id', '差异明细')

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for run in self:
            if run.date_from and run.date_to and run.date_from > run.date_to:
                raise ValidationError('起始日期不能晚于截止日期。')

    def action_run(self):
        for run in self:
            if run.state == 'done':
                raise ValidationError('该批次已执行，如需重跑请新建批次。')
            issues, checked = run.rule_id._run(run)
            run.line_ids.unlink()
            lines = [dict(issue, run_id=run.id) for issue in issues]
            if lines:
                self.env['doubao.reconcile.line'].create(lines)
            diff_total = sum(abs(issue.get('diff_amount') or 0.0) for issue in issues)
            run.write({
                'state': 'done',
                'checked_count': checked,
                'issue_count': len(issues),
                'critical_count': len([i for i in issues if i.get('severity') == 'critical']),
                'diff_amount_total': diff_total,
            })
            run.rule_id.last_run_date = fields.Datetime.now()
            run.summary = self.env['doubao.ai.service'].generate_reconcile_summary(run)
            run._message_log_summary()
        return True

    def _message_log_summary(self):
        for run in self:
            run.message_post(body='对账完成：检查 %s 笔，差异 %s 条，差异金额合计 %.2f' % (
                run.checked_count, run.issue_count, run.diff_amount_total))

    def action_generate_summary(self):
        for run in self:
            run.summary = self.env['doubao.ai.service'].generate_reconcile_summary(run)
        return True

    def action_view_lines(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': '差异明细',
            'res_model': 'doubao.reconcile.line',
            'view_mode': 'list,form',
            'domain': [('run_id', '=', self.id)],
            'context': {'default_run_id': self.id},
        }


class DoubaoReconcileLine(models.Model):
    _name = 'doubao.reconcile.line'
    _description = '对账差异明细'
    _order = 'severity_sequence, diff_amount desc, id desc'

    run_id = fields.Many2one('doubao.reconcile.run', '对账批次', required=True, ondelete='cascade')
    rule_id = fields.Many2one(related='run_id.rule_id', store=True, string='对账规则')
    code = fields.Selection(related='run_id.code', store=True, string='对账类型')
    company_id = fields.Many2one(related='run_id.company_id', store=True)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id')
    issue_type = fields.Selection([
        ('invoice_diff', '开票金额差异'),
        ('to_invoice', '逾期未开票'),
        ('overdue_receivable', '逾期应收'),
        ('payment_unmatched', '收款未核销'),
        ('goods_no_bill', '货到票未到'),
        ('bill_no_goods', '票到货未到'),
        ('qty_diff', '数量差异'),
        ('stock_value_diff', '库存与总账差异'),
        ('no_stock_account', '未配置存货科目'),
        ('other', '其他'),
    ], string='差异类型', required=True, default='other')
    issue_type_name = fields.Char('差异类型名称', compute='_compute_issue_type_name')
    severity = fields.Selection([
        ('info', '提示'),
        ('warning', '关注'),
        ('critical', '严重'),
    ], string='严重度', default='warning', required=True)
    severity_sequence = fields.Integer(compute='_compute_severity_sequence', store=True)
    res_model = fields.Char('关联模型')
    res_id = fields.Integer('关联记录 ID')
    reference = fields.Char('单据/对象')
    partner_id = fields.Many2one('res.partner', '业务伙伴')
    amount_expected = fields.Monetary('应有金额', currency_field='currency_id')
    amount_actual = fields.Monetary('实际金额', currency_field='currency_id')
    diff_amount = fields.Monetary('差异金额', currency_field='currency_id')
    qty_expected = fields.Float('应有数量', digits='Product Unit')
    qty_actual = fields.Float('实际数量', digits='Product Unit')
    message = fields.Char('差异说明')
    suggestion = fields.Text('处理建议')
    state = fields.Selection([
        ('open', '待处理'),
        ('ignored', '已忽略'),
        ('resolved', '已处理'),
    ], default='open', string='处理状态', copy=False)
    resolution_note = fields.Char('处理备注')

    @api.depends('issue_type')
    def _compute_issue_type_name(self):
        labels = dict(self._fields['issue_type'].selection)
        for line in self:
            line.issue_type_name = labels.get(line.issue_type, line.issue_type)

    @api.depends('severity')
    def _compute_severity_sequence(self):
        mapping = {'critical': 0, 'warning': 1, 'info': 2}
        for line in self:
            line.severity_sequence = mapping.get(line.severity, 3)

    def action_open_record(self):
        self.ensure_one()
        if not self.res_model or self.res_model not in self.env or not self.res_id:
            return False
        return {
            'type': 'ir.actions.act_window',
            'res_model': self.res_model,
            'res_id': self.res_id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_ignore(self):
        self.write({'state': 'ignored'})
        return True

    def action_resolve(self):
        self.write({'state': 'resolved'})
        return True


