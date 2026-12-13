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
    # 默认值：取当前用户所在岗位
    # ------------------------------------------------------------------
    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        user = self.env.user
        stations = self.env['mes.workstation'].search([('user_ids', 'in', user.id)], limit=1)
        if not stations:
            stations = self.env['mes.workstation'].search([], limit=1)
        if stations:
            res.setdefault('workstation_id', stations.id)
            if len(stations.process_ids) == 1:
                res.setdefault('process_id', stations.process_ids.id)
        return res

    @api.onchange('workstation_id')
    def _onchange_workstation(self):
        if self.workstation_id and len(self.workstation_id.process_ids) == 1:
            self.process_id = self.workstation_id.process_ids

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
    # 扫码过站
    # ------------------------------------------------------------------
    def action_scan(self):
        self.ensure_one()
        barcode = (self.barcode or '').strip()
        if not barcode:
            raise UserError('请先扫描产品二维码（或输入订单号）。')
        if not self.workstation_id:
            raise UserError('请选择岗位。')
        process = self.process_id
        if not process:
            raise UserError('请选择工序。')

        Log = self.env['mes.scan.log'].sudo()
        workstation = self.workstation_id
        try:
            order, line, message = self._do_scan(barcode, workstation, process)
        except UserError as err:
            Log._log(barcode, 'blocked', str(err), order=self.order_id, process=process, workstation=workstation)
            self.write({
                'result_level': 'blocked',
                'result_message': '【拦截】%s' % err,
                'barcode': False,
            })
            raise
        self.write({
            'order_id': order.id,
            'result_level': 'ok' if self.qty_ng <= 0 else 'ng',
            'result_message': message,
            'barcode': False,
            'qty_ok': 1.0,
            'qty_ng': 0.0,
            'remark': False,
            'ack_now': False,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def _do_scan(self, barcode, workstation, process):
        user = self.env.user
        if not workstation._allowed_for_user(user):
            raise UserError('您不在岗位「%s」的人员名单里，不能在此岗位扫码。' % workstation.name)
        if process not in workstation.process_ids:
            raise UserError('岗位「%s」不负责工序「%s」。' % (workstation.name, process.name))

        order = self._find_order(barcode)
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
        return Order.browse()
