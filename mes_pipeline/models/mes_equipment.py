# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

EQUIPMENT_STATE_SELECTION = [
    ('normal', '正常'),
    ('warning', '异常（不影响生产）'),
    ('fault', '故障（停机）'),
]

CHECK_RESULT_SELECTION = [
    ('ok', '全部合格'),
    ('warning', '异常（不影响生产）'),
    ('fault', '故障（停机）'),
]

SHIFT_SELECTION = [
    ('day', '白班'),
    ('middle', '中班'),
    ('night', '夜班'),
]


class MesDepartment(models.Model):
    _name = 'mes.department'
    _description = 'MES 部门'
    _order = 'sequence, name'

    name = fields.Char(string='部门名称', required=True)
    code = fields.Char(string='部门编码')
    sequence = fields.Integer(string='顺序', default=10)
    note = fields.Char(string='说明')
    active = fields.Boolean(string='启用', default=True)

    _name_uniq = models.Constraint('unique(name)', '部门名称不能重复')


class MesEquipmentTypeCheckItem(models.Model):
    _name = 'mes.equipment.type.check.item'
    _description = '设备类型默认点检项目'
    _order = 'sequence, id'

    type_id = fields.Many2one('mes.equipment.type', string='设备类型', required=True, ondelete='cascade')
    sequence = fields.Integer(string='顺序', default=10)
    name = fields.Char(string='点检项目', required=True)
    standard = fields.Char(string='点检标准')
    required = fields.Boolean(string='必检', default=True)


class MesEquipmentType(models.Model):
    _name = 'mes.equipment.type'
    _description = '设备类型'
    _order = 'sequence, name'

    name = fields.Char(string='类型名称', required=True)
    code = fields.Char(string='类型编码')
    sequence = fields.Integer(string='顺序', default=10)
    note = fields.Char(string='说明')
    active = fields.Boolean(string='启用', default=True)
    check_item_ids = fields.One2many('mes.equipment.type.check.item', 'type_id', string='默认点检项目')
    equipment_count = fields.Integer(string='设备数量', compute='_compute_equipment_count')

    _name_uniq = models.Constraint('unique(name)', '设备类型名称不能重复')

    def _compute_equipment_count(self):
        data = self.env['mes.equipment']._read_group(
            [('type_id', 'in', self.ids)], groupby=['type_id'], aggregates=['__count']
        )
        mapped = {t.id: c for t, c in data}
        for rec in self:
            rec.equipment_count = mapped.get(rec.id, 0)


class MesEquipment(models.Model):
    _name = 'mes.equipment'
    _description = '设备台账'
    _inherit = ['mail.thread']
    _order = 'code, id'

    name = fields.Char(string='设备名称', required=True, tracking=True)
    code = fields.Char(string='设备编号', required=True, index=True, tracking=True)
    sequence = fields.Integer(string='顺序', default=10)
    type_id = fields.Many2one('mes.equipment.type', string='设备类型', ondelete='restrict')
    department_id = fields.Many2one(
        'mes.department', string='归口部门', tracking=True,
        default=lambda self: self._default_department_id(),
        help='设备部归口管理全部生产设备；点检责任人也隶属于该部门。')
    owner_id = fields.Many2one('res.users', string='设备责任人', tracking=True,
                               help='设备部指定的点检责任人')
    location = fields.Char(string='安装位置', help='车间 / 产线 / 工段')
    workstation_id = fields.Many2one('mes.workstation', string='绑定岗位')
    process_ids = fields.Many2many('mes.process', 'mes_equipment_process_rel',
                                   'equipment_id', 'process_id', string='关联工序')
    serial_no = fields.Char(string='出厂编号')
    manufacturer = fields.Char(string='制造厂家')
    purchase_date = fields.Date(string='启用日期')

    state = fields.Selection(EQUIPMENT_STATE_SELECTION, string='设备状态',
                             default='normal', required=True, tracking=True)
    state_note = fields.Char(string='状态说明', tracking=True)
    state_date = fields.Datetime(string='状态变更时间', readonly=True)
    state_user_id = fields.Many2one('res.users', string='状态变更人', readonly=True)

    check_period = fields.Selection([
        ('daily', '每日'),
        ('shift', '每班'),
        ('weekly', '每周'),
    ], string='点检频次', default='daily', required=True)

    check_ids = fields.One2many('mes.equipment.check', 'equipment_id', string='点检记录')
    check_count = fields.Integer(string='点检单数', compute='_compute_check_count')

    last_check_date = fields.Date(string='最近点检日期', readonly=True)
    last_check_result = fields.Selection(CHECK_RESULT_SELECTION, string='最近点检结果', readonly=True)
    last_checker_id = fields.Many2one('res.users', string='最近点检人', readonly=True)

    today_checked = fields.Boolean(string='今日已点检', compute='_compute_today_checked',
                                   search='_search_today_checked')
    need_check = fields.Boolean(string='今日待点检', compute='_compute_today_checked',
                                search='_search_today_checked')

    note = fields.Text(string='备注')
    active = fields.Boolean(string='启用', default=True)

    # ---------- 保养与维修（MTBF / MTTR） ----------
    maintenance_ids = fields.One2many('mes.equipment.maintenance', 'equipment_id', string='保养计划')
    repair_ids = fields.One2many('mes.equipment.repair', 'equipment_id', string='维修记录')
    next_maintenance_date = fields.Date(string='下次保养日期', compute='_compute_maintenance', store=True)
    maint_state = fields.Selection([
        ('none', '未排保养'),
        ('ok', '保养正常'),
        ('due', '即将到期'),
        ('overdue', '保养逾期'),
    ], string='保养状态', compute='_compute_maintenance', store=True)
    repair_count = fields.Integer(string='故障次数', compute='_compute_reliability', store=True)
    downtime_hours = fields.Float(string='累计停机(小时)', compute='_compute_reliability', store=True,
                                  digits=(10, 2))
    mttr_hours = fields.Float(string='MTTR(小时/次)', compute='_compute_reliability', store=True,
                              digits=(8, 2), help='平均修复时间＝累计停机时长 ÷ 故障次数')
    mtbf_days = fields.Float(string='MTBF(天)', compute='_compute_reliability', store=True,
                             digits=(8, 1), help='平均故障间隔＝(最近故障 − 首次故障) ÷ (故障次数 − 1)，至少 2 次故障才有意义')

    _code_uniq = models.Constraint('unique(code)', '设备编号不能重复')

    @api.depends('maintenance_ids.next_date', 'maintenance_ids.maint_state', 'maintenance_ids.active')
    def _compute_maintenance(self):
        for rec in self:
            plans = rec.maintenance_ids.filtered(lambda p: p.active and p.next_date)
            if not plans:
                rec.next_maintenance_date = False
                rec.maint_state = 'none'
                continue
            rec.next_maintenance_date = min(plans.mapped('next_date'))
            states = plans.mapped('maint_state')
            if 'overdue' in states:
                rec.maint_state = 'overdue'
            elif 'due' in states:
                rec.maint_state = 'due'
            else:
                rec.maint_state = 'ok'

    @api.depends('repair_ids.state', 'repair_ids.duration_hours', 'repair_ids.start_date')
    def _compute_reliability(self):
        for rec in self:
            reps = rec.repair_ids.filtered(lambda r: r.state == 'done')
            rec.repair_count = len(reps)
            rec.downtime_hours = sum(reps.mapped('duration_hours'))
            rec.mttr_hours = (rec.downtime_hours / rec.repair_count) if rec.repair_count else 0.0
            dates = sorted(reps.mapped('start_date'))
            if len(dates) >= 2:
                span = (dates[-1] - dates[0]).total_seconds() / 86400.0
                rec.mtbf_days = span / (len(dates) - 1)
            else:
                rec.mtbf_days = 0.0


    def _default_department_id(self):
        return self.env['mes.department'].search([('code', '=', 'EQUIP')], limit=1)

    def _compute_check_count(self):
        data = self.env['mes.equipment.check']._read_group(
            [('equipment_id', 'in', self.ids)], groupby=['equipment_id'], aggregates=['__count']
        )
        mapped = {e.id: c for e, c in data}
        for rec in self:
            rec.check_count = mapped.get(rec.id, 0)

    @api.depends('last_check_date', 'check_period', 'active')
    def _compute_today_checked(self):
        today = fields.Date.context_today(self)
        for rec in self:
            done = bool(rec.last_check_date) and rec.last_check_date == today
            rec.today_checked = done
            rec.need_check = (not done) and rec.active and rec.check_period in ('daily', 'shift')

    def _search_today_checked(self, operator, value):
        today = fields.Date.context_today(self)
        checked = self.env['mes.equipment.check'].search([
            ('check_date', '=', today), ('state', '=', 'done'),
        ]).equipment_id.ids
        positive = (operator == '=' and value) or (operator == '!=' and not value)
        return [('id', 'in' if positive else 'not in', checked)]

    # ---------- 状态维护（设备部） ----------
    def _write_state(self, new_state, note=None):
        now = fields.Datetime.now()
        for rec in self:
            rec.write({
                'state': new_state,
                'state_note': note if note is not None else rec.state_note,
                'state_date': now,
                'state_user_id': self.env.user.id,
            })
            label = dict(EQUIPMENT_STATE_SELECTION).get(new_state, new_state)
            rec.message_post(body=_('设备状态更新为「%s」%s') % (
                label, ('：' + note) if note else ''))

    def action_set_normal(self):
        self._write_state('normal')
        return True

    def action_set_warning(self):
        self._write_state('warning')
        return True

    def action_set_fault(self):
        self._write_state('fault')
        return True

    # ---------- 点检 ----------
    def _prepare_today_check_vals(self):
        self.ensure_one()
        today = fields.Date.context_today(self)
        return {
            'equipment_id': self.id,
            'check_date': today,
            'shift': 'day',
            'checker_id': self.env.user.id,
        }

    def action_create_today_check(self):
        """从设备卡片直接开今日点检单"""
        self.ensure_one()
        today = fields.Date.context_today(self)
        check = self.env['mes.equipment.check'].search([
            ('equipment_id', '=', self.id), ('check_date', '=', today),
        ], limit=1)
        if not check:
            check = self.env['mes.equipment.check'].create(self._prepare_today_check_vals())
        return {
            'type': 'ir.actions.act_window',
            'name': _('设备点检'),
            'res_model': 'mes.equipment.check',
            'res_id': check.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_open_checks(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('%s 点检记录') % self.name,
            'res_model': 'mes.equipment.check',
            'view_mode': 'list,form',
            'domain': [('equipment_id', '=', self.id)],
            'context': {'default_equipment_id': self.id},
        }

    @api.model
    def _cron_generate_daily_checks(self):
        """每天自动为需要点检的设备生成点检单（早班带走）"""
        today = fields.Date.context_today(self)
        equipment = self.search([('active', '=', True), ('check_period', 'in', ('daily', 'shift'))])
        Check = self.env['mes.equipment.check']
        existing = Check.search([
            ('check_date', '=', today), ('equipment_id', 'in', equipment.ids),
        ]).equipment_id.ids
        created = 0
        for equip in equipment:
            if equip.id in existing:
                continue
            vals = equip._prepare_today_check_vals()
            vals['checker_id'] = equip.owner_id.id or self.env.user.id
            Check.create(vals)
            created += 1
        return created
