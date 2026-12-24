# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models, _


class MesEquipmentMaintenance(models.Model):
    """机：保养计划（点检看「能不能干」，保养看「还能干多久」）"""
    _name = 'mes.equipment.maintenance'
    _description = '设备保养计划'
    _order = 'next_date, equipment_id'
    _inherit = ['mail.thread']

    equipment_id = fields.Many2one('mes.equipment', string='设备', required=True,
                                   ondelete='cascade', index=True)
    name = fields.Char(string='保养项目', required=True)
    maint_type = fields.Selection([
        ('daily', '日常保养'),
        ('level1', '一级保养'),
        ('level2', '二级保养'),
        ('overhaul', '大修'),
    ], string='保养级别', default='level1', required=True)
    cycle_days = fields.Integer(string='保养周期(天)', default=30, required=True)
    last_date = fields.Date(string='上次保养日期')
    next_date = fields.Date(string='下次保养日期', compute='_compute_next', store=True)
    days_left = fields.Integer(string='剩余天数', compute='_compute_next', store=True)
    maint_state = fields.Selection([
        ('ok', '正常'),
        ('due', '即将到期'),
        ('overdue', '已逾期'),
    ], string='保养状态', compute='_compute_next', store=True)
    owner_id = fields.Many2one('res.users', string='保养责任人')
    standard = fields.Char(string='保养要求')
    note = fields.Text(string='备注')
    active = fields.Boolean(string='启用', default=True)

    @api.depends('last_date', 'cycle_days', 'equipment_id.purchase_date')
    def _compute_next(self):
        today = fields.Date.context_today(self)
        for rec in self:
            base = rec.last_date or rec.equipment_id.purchase_date
            if not base or not rec.cycle_days:
                rec.next_date = False
                rec.days_left = 0
                rec.maint_state = 'ok'
                continue
            rec.next_date = base + timedelta(days=rec.cycle_days)
            left = (rec.next_date - today).days
            rec.days_left = left
            if left < 0:
                rec.maint_state = 'overdue'
            elif left <= 7:
                rec.maint_state = 'due'
            else:
                rec.maint_state = 'ok'

    def action_done(self):
        for rec in self:
            rec.last_date = fields.Date.context_today(self)
            rec.message_post(body=_('保养完成：%s（%s）') % (rec.name, rec.maint_type))
        return True


class MesEquipmentRepair(models.Model):
    """机：维修工单（停机记录 → MTBF / MTTR）"""
    _name = 'mes.equipment.repair'
    _description = '设备维修工单'
    _order = 'start_date desc, id desc'
    _inherit = ['mail.thread']

    name = fields.Char(string='维修单号', default='/', copy=False, index=True)
    equipment_id = fields.Many2one('mes.equipment', string='设备', required=True,
                                   ondelete='cascade', index=True)
    check_id = fields.Many2one('mes.equipment.check', string='关联点检单')
    fault_desc = fields.Text(string='故障现象', required=True)
    fault_type = fields.Selection([
        ('mechanical', '机械'),
        ('electrical', '电气'),
        ('hydraulic', '液压/气动'),
        ('control', '控制系统'),
        ('other', '其他'),
    ], string='故障类别', default='mechanical')
    state = fields.Selection([
        ('open', '维修中'),
        ('done', '已修复'),
    ], string='状态', default='open', required=True, tracking=True)
    start_date = fields.Datetime(string='停机时间', default=fields.Datetime.now, required=True)
    end_date = fields.Datetime(string='修复时间')
    duration_hours = fields.Float(string='停机时长(小时)', compute='_compute_duration', store=True)
    repair_user_id = fields.Many2one('res.users', string='维修人')
    cause = fields.Char(string='故障原因')
    action_taken = fields.Text(string='维修措施')
    spare_parts = fields.Char(string='更换备件')
    note = fields.Text(string='备注')

    _name_uniq = models.Constraint('unique(name)', '维修单号不能重复')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('mes.equipment.repair') or '/'
        return super().create(vals_list)

    @api.depends('start_date', 'end_date')
    def _compute_duration(self):
        for rec in self:
            if rec.start_date and rec.end_date:
                rec.duration_hours = (rec.end_date - rec.start_date).total_seconds() / 3600.0
            else:
                rec.duration_hours = 0.0

    def action_finish(self):
        """修复完成：填修复时间、状态置已修复，可选择把设备恢复绿色"""
        now = fields.Datetime.now()
        for rec in self:
            if not rec.end_date:
                rec.end_date = now
            rec.state = 'done'
            rec.message_post(body=_('维修完成，停机 %s 小时') % round(rec.duration_hours, 2))
        return True

    def action_finish_and_normal(self):
        self.action_finish()
        self.mapped('equipment_id').action_set_normal()
        return True
