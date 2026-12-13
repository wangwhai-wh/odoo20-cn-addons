# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models

PURPOSE_SELECTION = [
    ('cs_reply', '客服答复'),
    ('reconcile_summary', '对账结论'),
    ('test', '连接测试'),
    ('other', '其他'),
]


class DoubaoAiLog(models.Model):
    _name = 'doubao.ai.log'
    _description = '豆包 AI 调用日志'
    _order = 'create_date desc, id desc'

    purpose = fields.Selection(PURPOSE_SELECTION, string='用途', default='other', required=True, index=True)
    model = fields.Char('模型 / 接入点')
    user_id = fields.Many2one('res.users', '发起人', default=lambda self: self.env.user)
    duration_ms = fields.Integer('耗时（毫秒）')
    success = fields.Boolean('成功', default=False, index=True)
    http_status = fields.Integer('HTTP 状态')
    attempt = fields.Integer('调用次数', default=1, help='含重试的总次数')
    prompt_tokens = fields.Integer('输入 tokens')
    completion_tokens = fields.Integer('输出 tokens')
    total_tokens = fields.Integer('合计 tokens')
    error = fields.Text('错误信息')
    request_excerpt = fields.Text('请求摘要')
    response_excerpt = fields.Text('返回摘要')
    company_id = fields.Many2one('res.company', '公司', default=lambda self: self.env.company)

    @api.model
    def _cron_purge_logs(self, days=None):
        """清理历史调用日志，默认保留 90 天。"""
        if days is None:
            raw = self.env['ir.config_parameter'].sudo().get_str('doubao_ai.log_keep_days') or '90'
            try:
                days = int(float(raw))
            except ValueError:
                days = 90
        if days <= 0:
            return 0
        limit = fields.Datetime.now() - timedelta(days=days)
        old = self.sudo().search([('create_date', '<', limit)])
        count = len(old)
        old.unlink()
        return count