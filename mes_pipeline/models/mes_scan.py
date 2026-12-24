# -*- coding: utf-8 -*-
from odoo import api, fields, models


class MesScanLog(models.Model):
    _name = 'mes.scan.log'
    _description = '扫码记录'
    _order = 'create_date desc, id desc'

    barcode = fields.Char(string='扫描码')
    order_id = fields.Many2one('mes.order', string='生产订单', ondelete='set null', index=True)
    process_id = fields.Many2one('mes.process', string='工序', ondelete='set null')
    workstation_id = fields.Many2one('mes.workstation', string='岗位', ondelete='set null')
    user_id = fields.Many2one('res.users', string='操作人', default=lambda self: self.env.user, required=True)
    result = fields.Selection([
        ('ok', '合格过站'),
        ('ng', '不合格'),
        ('blocked', '被拦截'),
    ], string='结果', required=True, default='blocked')
    message = fields.Char(string='系统提示')
    qty_ok = fields.Float(string='合格数', default=0.0)
    qty_ng = fields.Float(string='不合格数', default=0.0)
    lot_id = fields.Many2one('mes.material.lot', string='成品批次',
                             related='order_id.lot_id', store=True, readonly=True)

    @api.model
    def _log(self, barcode, result, message, order=None, process=None, workstation=None, qty_ok=0.0, qty_ng=0.0):
        return self.create({
            'barcode': barcode,
            'order_id': order.id if order else False,
            'process_id': process.id if process else False,
            'workstation_id': workstation.id if workstation else False,
            'user_id': self.env.user.id,
            'result': result,
            'message': message,
            'qty_ok': qty_ok,
            'qty_ng': qty_ng,
        })
