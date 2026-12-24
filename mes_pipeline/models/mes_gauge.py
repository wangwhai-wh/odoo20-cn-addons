# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models, _


class MesGauge(models.Model):
    """测：量检具 / 测量设备台账与校准"""
    _name = 'mes.gauge'
    _description = '量检具台账'
    _order = 'next_calibration_date, code'

    name = fields.Char(string='量具名称', required=True)
    code = fields.Char(string='量具编号', required=True, index=True)
    gauge_type = fields.Selection([
        ('caliper', '卡尺'),
        ('micrometer', '千分尺'),
        ('plug', '塞规 / 环规'),
        ('gauge_block', '百分表 / 千分表'),
        ('torque', '扭力扳手'),
        ('cmm', '三坐标'),
        ('tester', '专用检具 / 测试仪'),
        ('other', '其他'),
    ], string='类型', default='caliper', required=True)
    range_spec = fields.Char(string='量程 / 规格')
    precision = fields.Char(string='精度 / 分度值')

    department_id = fields.Many2one('mes.department', string='归口部门')
    owner_id = fields.Many2one('res.users', string='保管人')
    location = fields.Char(string='存放位置')
    process_ids = fields.Many2many('mes.process', 'mes_gauge_process_rel',
                                   'gauge_id', 'process_id', string='用于工序')

    calibration_date = fields.Date(string='最近校准日期')
    calibration_cycle = fields.Integer(string='校准周期(月)', default=12, required=True)
    next_calibration_date = fields.Date(string='下次校准日期', compute='_compute_next_date', store=True)
    calibration_org = fields.Char(string='校准机构')

    out_of_service = fields.Boolean(string='停用 / 报废')
    days_left = fields.Integer(string='剩余天数', compute='_compute_state', store=True)
    cal_state = fields.Selection([
        ('valid', '校准有效'),
        ('expiring', '即将到期'),
        ('expired', '已超期'),
        ('scrapped', '停用报废'),
    ], string='校准状态', compute='_compute_state', store=True)

    note = fields.Text(string='备注')
    active = fields.Boolean(string='启用', default=True)

    calibration_ids = fields.One2many('mes.gauge.calibration', 'gauge_id', string='校准记录')
    calibration_count = fields.Integer(string='校准次数', compute='_compute_calibration_count')

    _code_uniq = models.Constraint('unique(code)', '量具编号不能重复')

    def _compute_calibration_count(self):
        data = self.env['mes.gauge.calibration']._read_group(
            [('gauge_id', 'in', self.ids)], groupby=['gauge_id'], aggregates=['__count'])
        mapped = {g.id: c for g, c in data}
        for rec in self:
            rec.calibration_count = mapped.get(rec.id, 0)

    @api.depends('calibration_date', 'calibration_cycle', 'out_of_service')
    def _compute_next_date(self):
        for rec in self:
            if rec.calibration_date and rec.calibration_cycle:
                rec.next_calibration_date = rec.calibration_date + timedelta(days=30 * rec.calibration_cycle)
            else:
                rec.next_calibration_date = False

    @api.depends('next_calibration_date', 'out_of_service')
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if rec.out_of_service:
                rec.cal_state = 'scrapped'
                rec.days_left = 0
            elif not rec.next_calibration_date:
                rec.cal_state = 'expired'
                rec.days_left = 0
            else:
                left = (rec.next_calibration_date - today).days
                rec.days_left = left
                if left < 0:
                    rec.cal_state = 'expired'
                elif left <= 30:
                    rec.cal_state = 'expiring'
                else:
                    rec.cal_state = 'valid'

    def action_calibrated_today(self):
        self.write({'calibration_date': fields.Date.context_today(self)})
        for rec in self:
            self.env['mes.gauge.calibration'].create({
                'gauge_id': rec.id,
                'cal_date': fields.Date.context_today(self),
                'org': rec.calibration_org or '内部计量室',
                'result': 'ok',
                'user_id': self.env.user.id,
                'note': '现场一键登记校准',
            })
        return True


class MesGaugeCalibration(models.Model):
    """测：校准记录（量具的"体检档案"，超期判定与追溯都靠它）"""
    _name = 'mes.gauge.calibration'
    _description = '量具校准记录'
    _order = 'cal_date desc, id desc'

    gauge_id = fields.Many2one('mes.gauge', string='量具', required=True,
                               ondelete='cascade', index=True)
    cal_date = fields.Date(string='校准日期', required=True,
                           default=lambda self: fields.Date.context_today(self))
    org = fields.Char(string='校准机构')
    cert_no = fields.Char(string='证书编号')
    result = fields.Selection([
        ('ok', '合格'),
        ('limited', '限用'),
        ('ng', '不合格'),
    ], string='校准结论', default='ok', required=True)
    next_date = fields.Date(string='下次校准日期')
    user_id = fields.Many2one('res.users', string='登记人', default=lambda self: self.env.user)
    note = fields.Char(string='备注')

