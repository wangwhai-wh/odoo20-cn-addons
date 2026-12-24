# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .mes_equipment import CHECK_RESULT_SELECTION, SHIFT_SELECTION, EQUIPMENT_STATE_SELECTION


class MesEquipmentCheck(models.Model):
    _name = 'mes.equipment.check'
    _description = '设备点检单'
    _inherit = ['mail.thread']
    _order = 'check_date desc, id desc'

    name = fields.Char(string='点检单号', compute='_compute_name', store=True)
    equipment_id = fields.Many2one('mes.equipment', string='设备', required=True,
                                   ondelete='cascade', index=True)
    equipment_code = fields.Char(related='equipment_id.code', string='设备编号', store=True)
    equipment_type_id = fields.Many2one(related='equipment_id.type_id', string='设备类型', store=True)
    department_id = fields.Many2one(related='equipment_id.department_id', string='归口部门', store=True)
    location = fields.Char(related='equipment_id.location', string='安装位置')

    check_date = fields.Date(string='点检日期', required=True,
                             default=lambda self: fields.Date.context_today(self), index=True)
    shift = fields.Selection(SHIFT_SELECTION, string='班次', default='day', required=True)
    checker_id = fields.Many2one('res.users', string='点检人', required=True,
                                 default=lambda self: self.env.user)
    state = fields.Selection([('draft', '待点检'), ('done', '已完成')],
                             string='状态', default='draft', required=True, tracking=True)
    result = fields.Selection(CHECK_RESULT_SELECTION, string='点检结果', default='ok', tracking=True)
    done_date = fields.Datetime(string='提交时间', readonly=True)

    line_ids = fields.One2many('mes.equipment.check.line', 'check_id', string='点检明细')
    line_total = fields.Integer(string='项目数', compute='_compute_line_stats')
    line_ng = fields.Integer(string='不合格项', compute='_compute_line_stats')
    note = fields.Text(string='点检结论 / 处理措施')

    _equipment_date_shift_uniq = models.Constraint(
        'unique(equipment_id, check_date, shift)',
        '同一设备、同一天、同一班次只能有一张点检单')

    @api.depends('equipment_id.code', 'equipment_id.name', 'check_date', 'shift')
    def _compute_name(self):
        labels = dict(SHIFT_SELECTION)
        for rec in self:
            equip = rec.equipment_id
            rec.name = '%s · %s · %s' % (
                equip.code or equip.name or _('设备'),
                rec.check_date or '',
                labels.get(rec.shift, ''),
            )

    @api.depends('line_ids.result')
    def _compute_line_stats(self):
        for rec in self:
            rec.line_total = len(rec.line_ids)
            rec.line_ng = len(rec.line_ids.filtered(lambda l: l.result == 'ng'))

    @api.model_create_multi
    def create(self, vals_list):
        checks = super().create(vals_list)
        for check in checks:
            if not check.line_ids:
                check._fill_lines_from_template()
        return checks

    def _fill_lines_from_template(self):
        self.ensure_one()
        items = self.equipment_id.type_id.check_item_ids
        if not items:
            return
        self.write({'line_ids': [(0, 0, {
            'sequence': item.sequence,
            'item_name': item.name,
            'standard': item.standard,
            'result': 'ok',
        }) for item in items]})

    # ---------- 提交 ----------
    def action_confirm_ok(self):
        for rec in self:
            if any(line.result == 'ng' for line in rec.line_ids):
                raise UserError(_('存在不合格的点检项，请用「标记异常」或「标记故障」提交。'))
        self._finish('ok')
        return True

    def action_mark_warning(self):
        self._finish('warning')
        return True

    def action_mark_fault(self):
        self._finish('fault')
        return True

    def _finish(self, result):
        state_map = {'ok': 'normal', 'warning': 'warning', 'fault': 'fault'}
        for rec in self:
            rec.write({'state': 'done', 'result': result, 'done_date': fields.Datetime.now()})
            equip = rec.equipment_id
            vals = {
                'last_check_date': rec.check_date,
                'last_check_result': result,
                'last_checker_id': rec.checker_id.id,
            }
            # 故障设备必须由设备部人工确认修复后才转绿，点检合格不会自动解除故障
            if not (equip.state == 'fault' and result != 'fault'):
                vals.update({
                    'state': state_map[result],
                    'state_note': rec.note or dict(CHECK_RESULT_SELECTION).get(result),
                    'state_date': fields.Datetime.now(),
                    'state_user_id': self.env.user.id,
                })
            equip.write(vals)
            label = dict(CHECK_RESULT_SELECTION).get(result)
            body = _('点检完成：%s，点检人 %s') % (label, rec.checker_id.name)
            if equip.state == 'fault' and result == 'ok':
                body += _('；设备仍为故障状态，请设备部修复后手动置为「正常」')
            if rec.line_ng:
                body += _('；不合格项 %s 项') % rec.line_ng
            if rec.note:
                body += '；' + rec.note
            equip.message_post(body=body)
            rec.message_post(body=body)

    def action_reset_draft(self):
        self.write({'state': 'draft', 'done_date': False})
        for equip in self.equipment_id:
            last = self.search([
                ('equipment_id', '=', equip.id),
                ('state', '=', 'done'),
            ], order='check_date desc, id desc', limit=1)
            equip.write({
                'last_check_date': last.check_date or False,
                'last_check_result': last.result or False,
                'last_checker_id': last.checker_id.id if last else False,
            })
        return True


class MesEquipmentCheckLine(models.Model):
    _name = 'mes.equipment.check.line'
    _description = '设备点检明细'
    _order = 'sequence, id'

    check_id = fields.Many2one('mes.equipment.check', string='点检单', required=True, ondelete='cascade')
    sequence = fields.Integer(string='顺序', default=10)
    item_name = fields.Char(string='点检项目', required=True)
    standard = fields.Char(string='点检标准')
    result = fields.Selection([('ok', '合格'), ('ng', '不合格')], string='结果', default='ok', required=True)
    note = fields.Char(string='异常描述')
