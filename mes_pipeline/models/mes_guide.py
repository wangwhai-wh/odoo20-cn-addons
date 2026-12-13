# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError


class MesProcessGuide(models.Model):
    _name = 'mes.process.guide'
    _description = '工艺指南（PDF）'
    _order = 'process_id, version desc, id desc'
    _rec_name = 'display_name'

    name = fields.Char(string='指南名称', required=True)
    display_name = fields.Char(string='名称', compute='_compute_display_name', store=True)
    process_id = fields.Many2one('mes.process', string='工序', required=True, ondelete='cascade')
    workstation_ids = fields.Many2many('mes.workstation', 'mes_guide_workstation_rel',
                                       'guide_id', 'workstation_id', string='下发岗位')
    version = fields.Char(string='版本', default='V1.0')
    state = fields.Selection([
        ('draft', '草稿'),
        ('published', '已下发'),
        ('withdrawn', '已撤回'),
    ], string='状态', default='draft', required=True)
    pdf_file = fields.Binary(string='工艺指南 PDF', attachment=True)
    pdf_filename = fields.Char(string='文件名')
    require_ack = fields.Boolean(string='要求阅读确认', default=True,
                                 help='勾选后，操作工首次扫描该工序前必须确认已阅读本指南')
    note = fields.Text(string='说明')
    published_by = fields.Many2one('res.users', string='下发人', readonly=True)
    published_date = fields.Datetime(string='下发时间', readonly=True)
    ack_ids = fields.One2many('mes.guide.ack', 'guide_id', string='阅读记录')
    ack_count = fields.Integer(string='阅读人数', compute='_compute_ack_count')
    active = fields.Boolean(string='启用', default=True)

    @api.depends('name', 'process_id.code', 'version')
    def _compute_display_name(self):
        for guide in self:
            guide.display_name = '%s %s · %s (%s)' % (
                guide.process_id.code or '', guide.process_id.name or '',
                guide.name or '', guide.version or '')

    @api.depends('ack_ids')
    def _compute_ack_count(self):
        for guide in self:
            guide.ack_count = len(guide.ack_ids)

    def action_publish(self):
        """技术部下发：必须有 PDF，必须指定工序与岗位。"""
        for guide in self:
            if not guide.pdf_file:
                raise UserError('请先上传工艺指南 PDF 再下发。')
            if not guide.process_id:
                raise UserError('请指定工序。')
            if not guide.workstation_ids:
                process_stations = guide.process_id.workstation_ids
                if not process_stations:
                    raise UserError('工序「%s」还没有对应岗位，请先在「工序与岗位」里维护。'
                                    % guide.process_id.name)
                guide.workstation_ids = [(6, 0, process_stations.ids)]
            guide.write({
                'state': 'published',
                'published_by': self.env.user.id,
                'published_date': fields.Datetime.now(),
            })
            guide.process_id.message_post(
                body='工艺指南「%s」已下发到岗位：%s' % (
                    guide.display_name,
                    '、'.join(guide.workstation_ids.mapped('name')))
            )
        return True

    def action_withdraw(self):
        self.write({'state': 'withdrawn'})
        return True

    def action_set_draft(self):
        self.write({'state': 'draft'})
        return True

    def action_open_pdf(self):
        self.ensure_one()
        if not self.pdf_file:
            raise UserError('该指南还没有上传 PDF。')
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s/%s/pdf_file?download=false' % (self._name, self.id),
            'target': 'new',
        }


class MesGuideAck(models.Model):
    _name = 'mes.guide.ack'
    _description = '工艺指南阅读确认'
    _order = 'ack_date desc'

    guide_id = fields.Many2one('mes.process.guide', string='工艺指南', required=True, ondelete='cascade')
    process_id = fields.Many2one(related='guide_id.process_id', string='工序', store=True)
    user_id = fields.Many2one('res.users', string='确认人', required=True,
                              default=lambda self: self.env.user)
    ack_date = fields.Datetime(string='确认时间', default=fields.Datetime.now, required=True)
    order_id = fields.Many2one('mes.order', string='生产订单')

    @api.model
    def _ensure_ack(self, guide, order=None):
        ack = self.search([('guide_id', '=', guide.id), ('user_id', '=', self.env.user.id)], limit=1)
        if not ack:
            ack = self.create({'guide_id': guide.id, 'order_id': order.id if order else False})
        return ack

    @api.model
    def _has_ack(self, guide):
        return bool(self.search_count([('guide_id', '=', guide.id), ('user_id', '=', self.env.user.id)]))
