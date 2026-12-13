import logging
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class FilingRecord(models.Model):
    _name = 'filing.record'
    _description = '备案台账'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_expiry asc, id desc'
    _rec_name = 'name'

    # ------------------------------------------------------------------
    # 字段
    # ------------------------------------------------------------------
    name = fields.Char('备案事项名称', required=True, tracking=True, index=True)
    reference = fields.Char(
        '备案编号', default='/', readonly=True, copy=False, index=True,
        help='系统内唯一编号，保存时按年份自动生成')
    category_id = fields.Many2one(
        'filing.category', string='备案类型', required=True,
        ondelete='restrict', tracking=True)
    filing_scope = fields.Text('备案范围/事项说明')

    external_no = fields.Char('外部备案号/证书编号', tracking=True)
    authority = fields.Char('备案机关')
    subject_id = fields.Many2one('res.partner', string='申报主体/单位')
    credit_code = fields.Char('统一社会信用代码')

    owner_id = fields.Many2one(
        'res.users', string='负责人', default=lambda self: self.env.user,
        tracking=True)
    handler_id = fields.Many2one('res.users', string='经办人')
    org_unit = fields.Char('承办部门')

    date_apply = fields.Date('申请日期')
    date_submitted = fields.Date('报送日期')
    date_filed = fields.Date('备案完成日期', tracking=True)
    date_start = fields.Date('生效日期')
    date_expiry = fields.Date('有效期至', tracking=True)
    days_to_expiry = fields.Integer('剩余天数', compute='_compute_expiry_info')
    expiry_state = fields.Selection([
        ('none', '无有效期'),
        ('ok', '有效'),
        ('expiring', '即将到期'),
        ('expired', '已超期'),
    ], string='有效期状态', compute='_compute_expiry_info')
    reminder_days = fields.Integer(
        '提前预警天数', related='category_id.reminder_days', readonly=True)

    state = fields.Selection([
        ('draft', '草稿'),
        ('submitted', '待初审'),
        ('first_approved', '待终审'),
        ('filed', '已备案'),
        ('change', '变更中'),
        ('expired', '已失效'),
        ('cancelled', '已注销'),
    ], string='状态', default='draft', required=True, tracking=True,
        copy=False, index=True)

    # 两级审批
    reviewer_id = fields.Many2one(
        'res.users', string='初审人', readonly=True, copy=False, tracking=True)
    review_date = fields.Date('初审日期', readonly=True, copy=False)
    review_note = fields.Char('初审意见')
    approver_id = fields.Many2one(
        'res.users', string='终审人', readonly=True, copy=False, tracking=True)
    approve_date = fields.Date('终审日期', readonly=True, copy=False)
    approve_note = fields.Char('终审意见')
    reject_reason = fields.Char(
        '驳回原因', help='驳回前必填，驳回后回到草稿并写入沟通记录')

    change_ids = fields.One2many('filing.change', 'record_id', string='变更记录')
    note = fields.Html('备注')

    company_id = fields.Many2one(
        'res.company', string='公司', required=True, index=True,
        default=lambda self: self.env.company)
    user_id = fields.Many2one(
        'res.users', string='建档人', readonly=True,
        default=lambda self: self.env.user)
    active = fields.Boolean('启用', default=True)

    _reference_unique = models.Constraint(
        'unique(reference, company_id)', '同一公司内备案编号必须唯一。')

    # ------------------------------------------------------------------
    # 计算
    # ------------------------------------------------------------------
    @api.depends('date_expiry', 'category_id.reminder_days')
    def _compute_expiry_info(self):
        today = fields.Date.context_today(self)
        for record in self:
            if not record.date_expiry:
                record.days_to_expiry = 0
                record.expiry_state = 'none'
                continue
            delta = (record.date_expiry - today).days
            record.days_to_expiry = delta
            reminder_days = record.category_id.reminder_days or 30
            if delta < 0:
                record.expiry_state = 'expired'
            elif delta <= reminder_days:
                record.expiry_state = 'expiring'
            else:
                record.expiry_state = 'ok'

    @api.onchange('category_id', 'date_filed')
    def _onchange_category_id(self):
        """按类型默认有效期自动推算到期日，只在到期日为空时填充。"""
        for record in self:
            category = record.category_id
            if not category or not category.requires_expiry or record.date_expiry:
                continue
            base = record.date_filed or fields.Date.context_today(record)
            if base and category.default_validity_days:
                record.date_expiry = base + timedelta(days=category.default_validity_days)

    # ------------------------------------------------------------------
    # 约束
    # ------------------------------------------------------------------
    @api.constrains('date_start', 'date_expiry')
    def _check_validity_dates(self):
        for record in self:
            if record.date_start and record.date_expiry and record.date_expiry < record.date_start:
                raise ValidationError('“有效期至”不能早于“生效日期”。')

    # ------------------------------------------------------------------
    # 创建
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('reference') or vals.get('reference') == '/':
                vals['reference'] = self.env['ir.sequence'].next_by_code('filing.record') or '/'
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # 状态流转
    # ------------------------------------------------------------------
    def action_submit(self):
        """提交初审：草稿或变更中的记录进入待初审，并清空上一轮审批痕迹。"""
        today = fields.Date.context_today(self)
        for record in self:
            record.write({
                'state': 'submitted',
                'date_submitted': record.date_submitted or today,
                'reviewer_id': False,
                'review_date': False,
                'review_note': False,
                'approver_id': False,
                'approve_date': False,
                'approve_note': False,
                'reject_reason': False,
            })

    def action_review_approve(self):
        """第一级：初审通过。"""
        today = fields.Date.context_today(self)
        for record in self:
            record.write({
                'state': 'first_approved',
                'reviewer_id': self.env.user.id,
                'review_date': today,
            })
            record.message_post(body='初审通过，待终审。')

    def action_review_reject(self):
        """第一级：初审驳回，回到草稿。"""
        for record in self:
            if not record.reject_reason:
                raise UserError('请先在“驳回原因”中填写理由，再执行初审驳回。')
            record.message_post(body='初审驳回：%s' % record.reject_reason)
            record.write({'state': 'draft', 'reject_reason': False})

    def action_approve(self):
        """第二级：终审通过，备案生效。"""
        today = fields.Date.context_today(self)
        for record in self:
            if record.category_id.requires_expiry and not record.date_expiry:
                raise UserError(
                    '备案类型“%s”要求登记有效期至，请先补全后再终审。'
                    % record.category_id.name)
            if record.reviewer_id and record.reviewer_id == self.env.user:
                raise UserError('终审人不能与初审人相同，两级审批需由不同人员完成。')
            record.write({
                'state': 'filed',
                'approver_id': self.env.user.id,
                'approve_date': today,
                'date_filed': record.date_filed or today,
                'date_start': record.date_start or today,
            })
            record.message_post(body='终审通过，备案生效。')

    def action_approve_reject(self):
        """第二级：终审驳回，回到草稿。"""
        for record in self:
            if not record.reject_reason:
                raise UserError('请先填写驳回原因，再执行终审驳回。')
            record.message_post(body='终审驳回：%s' % record.reject_reason)
            record.write({'state': 'draft', 'reject_reason': False})

    def action_mark_change(self):
        self.write({'state': 'change'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_reopen(self):
        self.write({'state': 'draft'})

    # ------------------------------------------------------------------
    # 定时任务
    # ------------------------------------------------------------------
    @api.model
    def _cron_check_expiry(self):
        """每日巡检：过期备案置为已失效，临近到期的给负责人挂待办。"""
        today = fields.Date.context_today(self)
        records = self.search([
            ('date_expiry', '!=', False),
            ('state', 'in', ('filed', 'change')),
        ])
        to_expire = records.filtered(lambda r: r.date_expiry < today)
        if to_expire:
            to_expire.write({'state': 'expired'})
            _logger.info('备案管理：%s 条备案已到期自动置为已失效', len(to_expire))

        for record in records - to_expire:
            if record.expiry_state != 'expiring' or not record.owner_id:
                continue
            summary = '备案即将到期：%s（%s）' % (record.name, record.date_expiry)
            if record.activity_ids.filtered(lambda activity: activity.summary == summary):
                continue
            record.activity_schedule(
                'mail.mail_activity_data_todo',
                date_deadline=record.date_expiry,
                summary=summary,
                note='请及时办理续期或变更，避免备案失效。',
                user_id=record.owner_id.id,
            )
