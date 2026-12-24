# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class MesEnvironmentLog(models.Model):
    """环：生产环境（温湿度 / 洁净度 / 照度 / 噪声）记录"""
    _name = 'mes.environment.log'
    _description = '生产环境记录'
    _order = 'log_date desc, id desc'

    name = fields.Char(string='记录号', compute='_compute_name', store=True)
    log_date = fields.Date(string='日期', required=True,
                           default=lambda self: fields.Date.context_today(self), index=True)
    shift = fields.Selection([('day', '白班'), ('middle', '中班'), ('night', '夜班')],
                             string='班次', default='day', required=True)
    workshop = fields.Char(string='车间 / 产线', required=True)
    workstation_id = fields.Many2one('mes.workstation', string='岗位')

    temperature = fields.Float(string='温度(℃)', digits=(5, 1))
    humidity = fields.Float(string='湿度(%)', digits=(5, 1))
    cleanliness = fields.Selection([
        ('normal', '一般环境'),
        ('class_100k', '十万级'),
        ('class_10k', '万级'),
        ('class_1k', '千级'),
        ('class_100', '百级'),
    ], string='洁净度', default='normal')
    illuminance = fields.Float(string='照度(Lux)', digits=(6, 0))
    noise = fields.Float(string='噪声(dB)', digits=(5, 1))

    temp_min = fields.Float(string='温度下限', default=18.0)
    temp_max = fields.Float(string='温度上限', default=28.0)
    humidity_min = fields.Float(string='湿度下限', default=40.0)
    humidity_max = fields.Float(string='湿度上限', default=70.0)

    is_abnormal = fields.Boolean(string='超限', compute='_compute_is_abnormal', store=True)
    recorder_id = fields.Many2one('res.users', string='记录人', default=lambda self: self.env.user)
    note = fields.Text(string='备注')

    # ---------- 环境必须挂到工单/批次上，才能反查"超限时段产出了什么" ----------
    order_id = fields.Many2one('mes.order', string='关联工单', index=True,
                               help='记录当时的在制工单，超限时可直接反查受影响的批次')
    lot_id = fields.Many2one('mes.material.lot', string='关联批次',
                             related='order_id.lot_id', store=True, readonly=True)
    handle_user_id = fields.Many2one('res.users', string='处置人')
    handle_note = fields.Text(string='处置措施', help='超限后的动作：停机、调温、隔离产品、复测…')
    is_handled = fields.Boolean(string='已处置', compute='_compute_is_handled', store=True)

    @api.depends('handle_note', 'handle_user_id')
    def _compute_is_handled(self):
        for rec in self:
            rec.is_handled = bool(rec.handle_note) and bool(rec.handle_user_id)

    def action_handle_now(self):
        """一键登记处置：处置人＝当前用户，处置说明待填写"""
        for rec in self:
            rec.write({
                'handle_user_id': self.env.user.id,
                'handle_note': rec.handle_note or '现场调温调湿并隔离当班产品，复测合格后恢复生产。',
            })
        return True

    @api.depends('log_date', 'shift', 'workshop')
    def _compute_name(self):
        labels = {'day': '白班', 'middle': '中班', 'night': '夜班'}
        for rec in self:
            rec.name = '%s %s %s' % (rec.log_date or '', rec.workshop or '', labels.get(rec.shift, ''))

    @api.depends('temperature', 'humidity', 'temp_min', 'temp_max', 'humidity_min', 'humidity_max')
    def _compute_is_abnormal(self):
        for rec in self:
            abnormal = False
            if rec.temperature and (rec.temperature < rec.temp_min or rec.temperature > rec.temp_max):
                abnormal = True
            if rec.humidity and (rec.humidity < rec.humidity_min or rec.humidity > rec.humidity_max):
                abnormal = True
            rec.is_abnormal = abnormal
