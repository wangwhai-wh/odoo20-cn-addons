# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class MesOperatorSkill(models.Model):
    """人：人员上岗资质（可操作工序 + 上岗证有效期）"""
    _name = 'mes.operator.skill'
    _description = '人员资质'
    _order = 'user_id, id'

    user_id = fields.Many2one('res.users', string='人员', required=True, ondelete='cascade')
    job_title = fields.Char(string='岗位职务')
    workstation_ids = fields.Many2many('mes.workstation', 'mes_operator_workstation_rel',
                                       'skill_id', 'workstation_id', string='可上岗岗位')
    process_ids = fields.Many2many('mes.process', 'mes_operator_process_rel',
                                   'skill_id', 'process_id', string='可操作工序')
    level = fields.Selection([
        ('junior', '初级'),
        ('middle', '中级'),
        ('senior', '高级'),
        ('expert', '技师'),
    ], string='技能等级', default='junior')

    certificate_no = fields.Char(string='上岗证编号')
    valid_from = fields.Date(string='发证日期')
    valid_until = fields.Date(string='有效期至')
    cert_file = fields.Binary(string='证件扫描件', attachment=True)
    cert_filename = fields.Char(string='扫描件文件名')
    last_training_date = fields.Date(string='最近培训日期')
    trainer_id = fields.Many2one('res.users', string='培训 / 考评人')
    multi_skill = fields.Char(string='兼会工序', help='同一人还会哪些工序，用于顶岗排班参考')

    days_left = fields.Integer(string='剩余天数', compute='_compute_state', store=True)
    skill_state = fields.Selection([
        ('valid', '有效'),
        ('expiring', '即将到期'),
        ('expired', '已过期'),
        ('none', '未登记有效期'),
    ], string='资质状态', compute='_compute_state', store=True)

    note = fields.Text(string='备注')
    active = fields.Boolean(string='启用', default=True)

    _user_uniq = models.Constraint('unique(user_id)', '同一人员只能有一条资质记录')

    @api.model
    def _skill_for(self, user):
        return self.sudo().search([('user_id', '=', user.id), ('active', '=', True)], limit=1)

    @api.model
    def _check_operate(self, user, process):
        """人 × 法：按人资质校验能否操作该工序（无资质记录则放行，避免锁死存量用户）"""
        skill = self._skill_for(user)
        if not skill:
            return
        if skill.skill_state == 'expired':
            raise UserError(_('上岗证「%s」已于 %s 过期，不能操作工序「%s」，请先完成复训与换证。') % (
                skill.certificate_no or '-', skill.valid_until, process.name))
        if skill.process_ids and process not in skill.process_ids:
            raise UserError(_('您没有工序「%s」的上岗资质（已授权：%s），请联系技术部授权后再操作。') % (
                process.name, '、'.join(skill.process_ids.mapped('name')) or '无'))

    @api.depends('valid_until')
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec.valid_until:
                rec.skill_state = 'none'
                rec.days_left = 0
                continue
            left = (rec.valid_until - today).days
            rec.days_left = left
            if left < 0:
                rec.skill_state = 'expired'
            elif left <= 30:
                rec.skill_state = 'expiring'
            else:
                rec.skill_state = 'valid'

