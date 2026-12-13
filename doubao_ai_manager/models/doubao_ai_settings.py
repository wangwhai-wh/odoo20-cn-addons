# -*- coding: utf-8 -*-
from odoo import api, fields, models

PARAMS = {
    'enabled': 'doubao_ai.enabled',
    'base_url': 'doubao_ai.base_url',
    'api_key': 'doubao_ai.api_key',
    'model': 'doubao_ai.model',
    'temperature': 'doubao_ai.temperature',
    'timeout': 'doubao_ai.timeout',
    'retries': 'doubao_ai.retries',
    'fail_streak_limit': 'doubao_ai.fail_streak_limit',
    'circuit_minutes': 'doubao_ai.circuit_minutes',
    'auto_reply_mode': 'doubao_ai.auto_reply_mode',
    'auto_reply_threshold': 'doubao_ai.auto_reply_threshold',
    'sla_hours': 'doubao_ai.sla_hours',
    'cs_models': 'doubao_ai.cs_models',
    'default_tolerance': 'doubao_ai.default_tolerance',
    'default_days_window': 'doubao_ai.default_days_window',
    'log_keep_days': 'doubao_ai.log_keep_days',
}

INT_KEYS = ('timeout', 'retries', 'fail_streak_limit', 'circuit_minutes',
            'sla_hours', 'default_days_window', 'log_keep_days')
FLOAT_KEYS = ('temperature', 'auto_reply_threshold', 'default_tolerance')


class DoubaoAiSettings(models.TransientModel):
    _name = 'doubao.ai.settings'
    _description = '豆包 AI 设置'

    enabled = fields.Boolean('启用大模型', default=True)
    base_url = fields.Char('接口地址', default='https://ark.cn-beijing.volces.com/api/v3')
    api_key = fields.Char('API Key')
    model = fields.Char('模型/推理接入点', default='doubao-seed-1-6-250615')
    temperature = fields.Float('温度', default=0.3, digits=(4, 2))
    timeout = fields.Integer('超时（秒）', default=30)
    retries = fields.Integer('失败重试次数', default=2, help='仅对网络错误与 429/5xx 重试，0 表示不重试')
    fail_streak_limit = fields.Integer('熔断失败次数', default=5, help='近 N 分钟内失败达到该次数就暂停外呼，0 表示不熔断')
    circuit_minutes = fields.Integer('熔断统计窗口（分钟）', default=10)
    auto_reply_mode = fields.Selection([
        ('off', '关闭自动客服'),
        ('draft', '仅生成草稿'),
        ('auto', '达到置信度自动发送'),
    ], string='自动客服模式', default='draft')
    auto_reply_threshold = fields.Float('自动发送置信度阈值', default=0.7, digits=(3, 2))
    sla_hours = fields.Integer('工单响应时限（小时）', default=24, help='超过该时长未回复的工单会标记为「超时未回复」')
    cs_models = fields.Char('监听来信的模型', default='sale.order,account.move,purchase.order,project.task',
                            help='英文逗号分隔的技术模型名')
    default_tolerance = fields.Float('默认金额容差', default=1.0, digits=(16, 2))
    default_days_window = fields.Integer('默认时间窗口（天）', default=7)
    log_keep_days = fields.Integer('调用日志保留天数', default=90, help='定时任务每天清理，0 表示永久保留')
    test_result = fields.Text('测试结果', readonly=True)
    circuit_state = fields.Char('熔断状态', compute='_compute_circuit_state')

    @api.depends('fail_streak_limit')
    def _compute_circuit_state(self):
        service = self.env['doubao.ai.service']
        cfg = service._get_config()
        opened, fails = service._circuit_open(cfg)
        for rec in self:
            if opened:
                rec.circuit_state = '熔断中：近 %s 分钟失败 %s 次，暂不外呼' % (cfg['circuit_minutes'], fails)
            else:
                rec.circuit_state = '正常：近 %s 分钟失败 %s 次（阈值 %s）' % (
                    cfg['circuit_minutes'], fails, cfg['fail_streak_limit'])

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ICP = self.env['ir.config_parameter'].sudo()
        values = {key: ICP.get_str(param) for key, param in PARAMS.items()}
        if 'enabled' in fields_list:
            res['enabled'] = values['enabled'] in ('1', 'True', 'true')
        for key in ('base_url', 'api_key', 'model', 'auto_reply_mode', 'cs_models'):
            if key in fields_list and values[key]:
                res[key] = values[key]
        for key in FLOAT_KEYS:
            if key in fields_list and values[key]:
                try:
                    res[key] = float(values[key])
                except ValueError:
                    pass
        for key in INT_KEYS:
            if key in fields_list and values[key]:
                try:
                    res[key] = int(float(values[key]))
                except ValueError:
                    pass
        return res

    def _write_params(self):
        ICP = self.env['ir.config_parameter'].sudo()
        ICP.set_str(PARAMS['enabled'], '1' if self.enabled else '0')
        for key in ('base_url', 'api_key', 'model', 'auto_reply_mode', 'cs_models'):
            ICP.set_str(PARAMS[key], getattr(self, key) or '')
        for key in FLOAT_KEYS:
            ICP.set_str(PARAMS[key], str(getattr(self, key)))
        for key in INT_KEYS:
            ICP.set_str(PARAMS[key], str(getattr(self, key)))

    def execute(self):
        self.ensure_one()
        self._write_params()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': '已保存',
                'message': '豆包 AI 配置已更新，新的对账批次与客服工单会立即生效。',
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    def action_test_connection(self):
        self.ensure_one()
        self._write_params()
        result = self.env['doubao.ai.service'].probe()
        if result['ok']:
            self.test_result = '连接成功\n模型：%s\n耗时：%s 毫秒\nHTTP：%s（共 %s 次调用）\n返回：%s' % (
                result['model'], result['duration_ms'], result['http_status'],
                result['attempt'], result['reply'] or '（空）')
        else:
            self.test_result = '连接失败\n模型：%s\nHTTP：%s\n耗时：%s 毫秒\n错误：%s\n' \
                               '请检查接口地址、API Key、模型名与服务器网络；详细过程见「调用日志」。' % (
                                   result['model'], result['http_status'] or '-',
                                   result['duration_ms'], result['error'] or '未知错误')
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'doubao.ai.settings',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_open_logs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'AI 调用日志',
            'res_model': 'doubao.ai.log',
            'view_mode': 'list,form',
            'domain': [('purpose', '=', 'test')],
            'context': {'search_default_group_purpose': 1},
            'target': 'current',
        }