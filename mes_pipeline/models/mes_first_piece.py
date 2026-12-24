# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class MesOrderGuide(models.Model):
    """法：开工时快照的工艺版本（改 SOP 不影响历史工单的举证）"""
    _name = 'mes.order.guide'
    _description = '工单工艺版本快照'
    _order = 'sequence, id'

    order_id = fields.Many2one('mes.order', string='生产订单', required=True,
                               ondelete='cascade', index=True)
    process_id = fields.Many2one('mes.process', string='工序', required=True, ondelete='restrict')
    sequence = fields.Integer(string='工序顺序', default=10)
    guide_id = fields.Many2one('mes.process.guide', string='工艺指南', ondelete='set null')
    guide_name = fields.Char(string='指南名称')
    version = fields.Char(string='版本')
    published_date = fields.Datetime(string='下发时间')
    require_ack = fields.Boolean(string='要求阅读确认')
    ack_count = fields.Integer(string='确认人数', compute='_compute_ack_count')

    def _compute_ack_count(self):
        Ack = self.env['mes.guide.ack'].sudo()
        for rec in self:
            rec.ack_count = Ack.search_count([('guide_id', '=', rec.guide_id.id)]) if rec.guide_id else 0


class MesFirstPiece(models.Model):
    """法 × 测：首件确认（首件不做，后面全是废品）"""
    _name = 'mes.first.piece'
    _description = '首件确认'
    _order = 'check_date desc, id desc'
    _inherit = ['mail.thread']

    name = fields.Char(string='首件单号', default='/', copy=False, index=True)
    order_id = fields.Many2one('mes.order', string='生产订单', required=True,
                               ondelete='cascade', index=True)
    process_id = fields.Many2one('mes.process', string='工序', required=True, ondelete='restrict')
    judge = fields.Selection([
        ('pending', '待判定'),
        ('ok', '首件合格'),
        ('ng', '首件不合格'),
    ], string='判定', default='pending', required=True, tracking=True)
    checker_id = fields.Many2one('res.users', string='确认人', default=lambda self: self.env.user)
    check_date = fields.Datetime(string='确认时间', default=fields.Datetime.now)
    gauge_id = fields.Many2one('mes.gauge', string='使用量具',
                               help='超期或停用的量具不能用于首件判定')
    measured_value = fields.Char(string='实测值', help='如：φ20.02 / 扭力 12.5N·m')
    image = fields.Binary(string='首件照片', attachment=True)
    note = fields.Text(string='说明 / 处置措施')

    _name_uniq = models.Constraint('unique(name)', '首件单号不能重复')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('mes.first.piece') or '/'
            self._check_gauge(vals.get('gauge_id'), vals.get('judge'))
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('gauge_id') or vals.get('judge'):
            self._check_gauge(vals.get('gauge_id') or self.gauge_id.id,
                              vals.get('judge') or self.judge)
        return super().write(vals)

    @api.model
    def _check_gauge(self, gauge_id, judge):
        """测：超期/停用的量具不能用于首件判定（硬拦截，不只是标红）"""
        if not gauge_id or judge not in ('ok', 'ng'):
            return
        gauge = self.env['mes.gauge'].browse(gauge_id)
        if gauge.out_of_service or gauge.cal_state == 'scrapped':
            raise UserError('量具「%s」已停用/报废，不能用于首件判定。' % gauge.name)
        if gauge.cal_state == 'expired':
            raise UserError('量具「%s」校准已超期（下次校准 %s），不能用于首件判定，请先送检。'
                            % (gauge.name, gauge.next_calibration_date or '未登记'))
