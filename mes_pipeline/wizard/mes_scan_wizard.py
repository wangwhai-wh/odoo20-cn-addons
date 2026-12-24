# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError


class MesScanWizard(models.TransientModel):
    _name = 'mes.scan.wizard'
    _description = '工序扫码台'

    workstation_id = fields.Many2one('mes.workstation', string='岗位')
    process_id = fields.Many2one('mes.process', string='工序')
    barcode = fields.Char(string='产品二维码')
    qty_ok = fields.Float(string='合格数', default=1.0)
    qty_ng = fields.Float(string='不合格数', default=0.0)
    remark = fields.Char(string='备注')

    order_id = fields.Many2one('mes.order', string='匹配到的订单', readonly=True)
    lot_name = fields.Char(string='成品批次', related='order_id.lot_id.name', readonly=True)
    result_level = fields.Selection([
        ('none', '待扫描'),
        ('ok', '合格过站'),
        ('ng', '不合格'),
        ('blocked', '被拦截'),
    ], string='扫描结果', default='none', readonly=True)
    result_message = fields.Text(string='系统提示', readonly=True)

    guide_id = fields.Many2one('mes.process.guide', string='本工序工艺指南', readonly=True)
    guide_name = fields.Char(string='指南', compute='_compute_guide')
    guide_filename = fields.Char(string='指南文件名', compute='_compute_guide')
    guide_require_ack = fields.Boolean(string='需阅读确认', compute='_compute_guide')
    guide_acked = fields.Boolean(string='此前已确认阅读', compute='_compute_guide')
    ack_now = fields.Boolean(string='我已阅读本工序工艺指南')
    process_hint = fields.Text(string='工艺要求', compute='_compute_guide')

    # ------------------------------------------------------------------
    # 扫码枪适配
    # ------------------------------------------------------------------
    profile_id = fields.Many2one('mes.scanner.profile', string='扫码枪配置',
                                 readonly=True, help='按当前人员自动带出，可在「扫码枪配置」里维护')
    auto_process = fields.Boolean(string='自动匹配工序', default=True,
                                  help='扫到产品码后自动取该订单在本岗位范围内的第一道待过工序')
    scanner_auto_submit = fields.Boolean(string='自动提交', compute='_compute_scanner')
    scanner_settle_ms = fields.Integer(string='静默判定(毫秒)', compute='_compute_scanner')
    scanner_sound = fields.Boolean(string='声音提示', compute='_compute_scanner')

    last_barcode = fields.Char(string='上次扫描码', readonly=True)
    last_scan_date = fields.Datetime(string='上次扫描时间', readonly=True)
    today_ok = fields.Integer(string='近24小时过站', compute='_compute_today_stats')
    today_blocked = fields.Integer(string='近24小时拦截', compute='_compute_today_stats')

    # ------------------------------------------------------------------
    # 默认值：取当前用户所在岗位
    # ------------------------------------------------------------------
    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        user = self.env.user
        profile = self.env['mes.scanner.profile']._profile_for_user(user)
        if profile:
            res.setdefault('profile_id', profile.id)
            res.setdefault('auto_process', profile.auto_process)
        stations = self.env['mes.workstation'].search([('user_ids', 'in', user.id)], limit=1)
        if not stations and profile and profile.default_workstation_id:
            stations = profile.default_workstation_id
        if not stations:
            stations = self.env['mes.workstation'].search([], limit=1)
        if stations:
            res.setdefault('workstation_id', stations.id)
            if len(stations.process_ids) == 1:
                res.setdefault('process_id', stations.process_ids.id)
        if not res.get('process_id') and profile and profile.default_process_id:
            res.setdefault('process_id', profile.default_process_id.id)
        return res

    @api.onchange('workstation_id')
    def _onchange_workstation(self):
        if self.workstation_id and len(self.workstation_id.process_ids) == 1:
            self.process_id = self.workstation_id.process_ids

    @api.depends('profile_id')
    def _compute_scanner(self):
        for wiz in self:
            profile = wiz.profile_id
            wiz.scanner_auto_submit = profile.auto_submit if profile else True
            wiz.scanner_settle_ms = profile.settle_ms if profile else 150
            wiz.scanner_sound = profile.sound if profile else True

    @api.depends('workstation_id')
    def _compute_today_stats(self):
        Log = self.env['mes.scan.log'].sudo()
        start = fields.Datetime.subtract(fields.Datetime.now(), hours=24)
        domain = [('user_id', '=', self.env.user.id), ('create_date', '>=', start)]
        ok = Log.search_count(domain + [('result', '=', 'ok')])
        blocked = Log.search_count(domain + [('result', 'in', ('blocked', 'ng'))])
        for wiz in self:
            wiz.today_ok = ok
            wiz.today_blocked = blocked

    # ------------------------------------------------------------------
    # 工艺指南（操作工无权直接看指南列表，这里按工序带出本岗位该看的那份）
    # ------------------------------------------------------------------
    def _guide(self):
        self.ensure_one()
        if not self.process_id:
            return self.env['mes.process.guide']
        return self.process_id.sudo()._published_guide()

    @api.depends('process_id', 'workstation_id')
    def _compute_guide(self):
        for wiz in self:
            guide = wiz._guide()
            wiz.guide_id = guide.id if guide else False
            wiz.guide_name = guide.display_name if guide else False
            wiz.guide_filename = guide.pdf_filename if guide else False
            wiz.guide_require_ack = guide.require_ack if guide else False
            wiz.guide_acked = self.env['mes.guide.ack'].sudo()._has_ack(guide) if guide else False
            wiz.process_hint = wiz.process_id.description or ''

    # ------------------------------------------------------------------
    # 查看 PDF
    # ------------------------------------------------------------------
    def action_view_guide(self):
        self.ensure_one()
        guide = self._guide()
        if not guide or not guide.pdf_file:
            raise UserError('本工序还没有下发工艺指南 PDF，请联系技术部。')
        return {
            'type': 'ir.actions.act_url',
            'url': '/mes/guide/%s' % guide.id,
            'target': 'new',
        }

    # ------------------------------------------------------------------
    # 供前端扫码框调用：返回结构化结果，不抛异常（连扫时界面不中断）
    # ------------------------------------------------------------------
    @api.model
    def api_scan(self, barcode, workstation_id=False, process_id=False,
                 qty_ok=1.0, qty_ng=0.0, remark=False, ack_now=False, auto_process=None):
        profile = self.env['mes.scanner.profile']._profile_for_user()
        wiz = self.create({
            'profile_id': profile.id if profile else False,
            'workstation_id': workstation_id or False,
            'process_id': process_id or False,
            'qty_ok': qty_ok if qty_ok not in (None, False) else 1.0,
            'qty_ng': qty_ng or 0.0,
            'remark': remark or False,
            'ack_now': bool(ack_now),
            'auto_process': profile.auto_process if auto_process is None else bool(auto_process),
        })
        return wiz._execute_scan(barcode)

    # ------------------------------------------------------------------
    # 扫码过站（页面按钮）
    # ------------------------------------------------------------------
    def action_scan(self):
        self.ensure_one()
        res = self._execute_scan(self.barcode)
        if res['level'] == 'blocked':
            raise UserError(res['message'])
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    # ------------------------------------------------------------------
    # 统一执行入口
    # ------------------------------------------------------------------
    def _execute_scan(self, raw_barcode):
        self.ensure_one()
        profile = self.profile_id or self.env['mes.scanner.profile']._profile_for_user()
        barcode = profile._normalize(raw_barcode) if profile else (raw_barcode or '').strip()
        min_len = profile.min_length if profile else 1
        if not barcode:
            return self._set_result('blocked', '没有读到有效条码（清洗后为空），请检查扫码枪配置里的前缀/后缀。')
        if len(barcode) < (min_len or 1):
            return self._set_result(
                'blocked', '条码「%s」只有 %s 位，短于配置的最短有效长度 %s，可能扫漏了。'
                           % (barcode, len(barcode), min_len))

        # 防连击：同一人同一码短时间内重复上来直接忽略。
        # 放在解析工序之前，是因为开了自动匹配工序后，扫码枪连击会让第二下"顺延"到
        # 下一道工序去过站——那是错的，必须先按码拦掉。
        dedup = profile.dedup_seconds if profile else 0
        workstation = self.workstation_id or (profile.default_workstation_id if profile else False)
        if not workstation:
            return self._set_result('blocked', '请先选择岗位。')
        if dedup:
            since = fields.Datetime.subtract(fields.Datetime.now(), seconds=dedup)
            dup = self.env['mes.scan.log'].sudo().search([
                ('barcode', '=', barcode),
                ('result', '=', 'ok'),
                ('user_id', '=', self.env.user.id),
                ('workstation_id', '=', workstation.id),
                ('create_date', '>=', since),
            ], limit=1)
            if dup:
                return self._set_result(
                    'blocked',
                    '重复扫描：码「%s」%s 秒内已在「%s」过站成功，本次忽略（避免扫码枪连击）。'
                    % (barcode, dedup, dup.process_id.name or '本工序'),
                    order=dup.order_id, process=dup.process_id)

        try:
            order = self._find_order(barcode)
            if not order:
                raise UserError('没找到与该二维码（%s）匹配的在制订单，请确认是否已开工或条码是否正确。'
                                % barcode)
            self.order_id = order
            process = self._resolve_process(order, workstation, profile)
            self.process_id = process
            order, line, message = self._do_scan(barcode, workstation, process, order=order)
        except UserError as err:
            self.env['mes.scan.log'].sudo()._log(
                barcode, 'blocked', str(err), order=self.order_id,
                process=self.process_id, workstation=workstation)
            return self._set_result('blocked', '【拦截】%s' % err,
                                    order=self.order_id, process=self.process_id)

        level = 'ok' if self.qty_ng <= 0 else 'ng'
        self.write({
            'result_level': level,
            'result_message': message,
            'barcode': False,
            'last_barcode': barcode,
            'last_scan_date': fields.Datetime.now(),
            'qty_ok': 1.0,
            'qty_ng': 0.0,
            'remark': False,
            'ack_now': False,
        })
        return self._result_dict(level, message)

    def _set_result(self, level, message, order=None, process=None):
        vals = {
            'result_level': level,
            'result_message': message,
            'barcode': False,
        }
        if order:
            vals['order_id'] = order.id
        if process:
            vals['process_id'] = process.id
        self.write(vals)
        return self._result_dict(level, message)

    def _result_dict(self, level, message):
        self.ensure_one()
        order = self.order_id
        process = self.process_id
        return {
            'level': level,
            'message': message,
            'order_id': order.id if order else False,
            'order_name': order.name if order else False,
            'process_id': process.id if process else False,
            'process_name': process.name if process else False,
            'done': order.done_count if order else 0,
            'total': order.total_count if order else 0,
            'progress': order.progress if order else 0.0,
            'today_ok': self.today_ok,
            'today_blocked': self.today_blocked,
            'last_barcode': self.last_barcode or False,
            'last_scan_date': fields.Datetime.to_string(self.last_scan_date) if self.last_scan_date else False,
        }

    # ------------------------------------------------------------------
    # 自动适配工序
    # ------------------------------------------------------------------
    def _resolve_process(self, order, workstation, profile):
        """决定这次扫的是哪道工序。

        1. 自动匹配开启时，优先取「手工选的那道工序」，前提是它属于本岗位且还没过站；
        2. 否则取该订单在本岗位范围内、顺序最靠前的待过工序；
        3. 都取不到时退回手工选择，让后面的校验给出明确原因。
        """
        manual = self.process_id
        allowed = workstation.process_ids
        if not allowed:
            raise UserError('岗位「%s」没有配置任何工序，请先到「工序与岗位」里绑定。' % workstation.name)
        if not self.auto_process:
            return manual or (allowed[:1] if len(allowed) == 1 else manual)
        if manual and manual in allowed:
            line = order.line_ids.filtered(lambda l: l.process_id == manual)[:1]
            if line and line.state != 'done':
                return manual
        pending = order.line_ids.filtered(
            lambda l: l.state == 'pending' and l.process_id in allowed).sorted('sequence')
        if pending:
            return pending[0].process_id
        # 本岗位范围内确实没有待过工序：把原因说清楚，而不是笼统地拦下
        nxt = order.current_process_id
        if nxt:
            raise UserError('订单 %s 当前该过「%s」，这道工序不在岗位「%s」的负责范围内。'
                            % (order.name, nxt.name, workstation.name))
        raise UserError('订单 %s 在本岗位「%s」的范围内没有待过的工序。' % (order.name, workstation.name))

    # ------------------------------------------------------------------
    def _do_scan(self, barcode, workstation, process, order=None):
        user = self.env.user
        if not workstation._allowed_for_user(user):
            raise UserError('您不在岗位「%s」的人员名单里，不能在此岗位扫码。' % workstation.name)
        if process not in workstation.process_ids:
            raise UserError('岗位「%s」不负责工序「%s」。' % (workstation.name, process.name))

        # 人：上岗资质校验（过期证 / 未授权工序一律拦下）
        self.env['mes.operator.skill']._check_operate(user, process)

        order = order or self._find_order(barcode)
        if not order:
            raise UserError('没找到与该二维码（%s）匹配的在制订单，请确认是否已开工或条码是否正确。' % barcode)
        self.order_id = order

        line = order.line_ids.filtered(lambda l: l.process_id == process)[:1]
        if not line:
            raise UserError('订单 %s 里没有工序「%s」，请检查工艺路线。' % (order.name, process.name))
        if line.state == 'done':
            raise UserError('订单 %s 的「%s」已过站，不能重复扫描。' % (order.name, process.name))

        previous = order.line_ids.filtered(
            lambda l: l.sequence < line.sequence and l.state != 'done')
        if previous:
            raise UserError('前置工序未完成：%s，请先完成再扫本工序。'
                            % '、'.join(previous.sorted('sequence').mapped('process_name')))

        guide = process.sudo()._published_guide()
        if guide and guide.require_ack and not self.env['mes.guide.ack'].sudo()._has_ack(guide):
            if not self.ack_now:
                raise UserError('首次扫描「%s」前，请先打开并阅读工艺指南，勾选「我已阅读」后再扫描。'
                                % process.name)
            self.env['mes.guide.ack'].sudo()._ensure_ack(guide, order)

        # 法 × 测：要求首件确认的工序，首件未判定合格前不准过站
        if process.require_first_piece:
            first = self.env['mes.first.piece'].sudo().search([
                ('order_id', '=', order.id), ('process_id', '=', process.id), ('judge', '=', 'ok'),
            ], limit=1)
            if not first:
                raise UserError('工序「%s」要求首件确认：请先做首件并在「首件确认」里判定合格，再扫码过站。'
                                % process.name)

        if self.qty_ng > 0:
            line.write({
                'qty_ng': line.qty_ng + self.qty_ng,
                'remark': self.remark or line.remark,
            })
            self.env['mes.scan.log'].sudo()._log(
                barcode, 'ng', '工序「%s」记录不合格 %s 件' % (process.name, self.qty_ng),
                order=order, process=process, workstation=workstation, qty_ng=self.qty_ng)
            return order, line, '【不合格】已记录 %s 件不合格，「%s」未过站，请返工后重扫。' % (
                self.qty_ng, process.name)

        line.write({
            'state': 'done',
            'scan_user_id': user.id,
            'scan_date': fields.Datetime.now(),
            'qty_ok': line.qty_ok + self.qty_ok,
            'remark': self.remark or line.remark,
        })
        self.env['mes.scan.log'].sudo()._log(
            barcode, 'ok', '工序「%s」过站成功' % process.name,
            order=order, process=process, workstation=workstation, qty_ok=self.qty_ok)
        order._mark_done_if_finished()
        return order, line, '【合格】订单 %s 的「%s」过站成功，当前进度 %s/%s。' % (
            order.name, process.name, order.done_count, order.total_count)

    def _find_order(self, barcode):
        Order = self.env['mes.order']
        order = Order.search([('name', '=', barcode), ('state', '=', 'in_progress')], limit=1)
        if order:
            return order
        candidates = Order.search([
            ('state', '=', 'in_progress'),
            ('product_barcode', '=', barcode),
        ])
        if len(candidates) == 1:
            return candidates
        if len(candidates) > 1:
            raise UserError('该产品有 %s 张在制订单（%s），请改扫订单号，避免过错单。'
                            % (len(candidates), '、'.join(candidates.mapped('name'))))
        # 条码能对上产品、但订单还没开工：给出更明确的提示，而不是笼统的"没找到"
        product = self.env['product.product'].search([('barcode', '=', barcode)], limit=1)
        if product:
            raise UserError('产品「%s」还没有在制的订单（或订单未开工），请先在「生产订单」里开工。'
                            % product.display_name)
        return Order.browse()