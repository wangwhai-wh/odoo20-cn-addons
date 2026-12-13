# -*- coding: utf-8 -*-
from odoo import api, fields, models

PARAMS = {
    'enabled': 'doubao_ai.enabled',
    'base_url': 'doubao_ai.base_url',
    'api_key': 'doubao_ai.api_key',
    'model': 'doubao_ai.model',
    'temperature': 'doubao_ai.temperature',
    'timeout': 'doubao_ai.timeout',
    'auto_reply_mode': 'doubao_ai.auto_reply_mode',
    'auto_reply_threshold': 'doubao_ai.auto_reply_threshold',
    'cs_models': 'doubao_ai.cs_models',
    'default_tolerance': 'doubao_ai.default_tolerance',
    'default_days_window': 'doubao_ai.default_days_window',
}


class DoubaoAiSettings(models.TransientModel):
    _name = 'doubao.ai.settings'
    _description = '豆包 AI 设置'

    enabled = fields.Boolean('启用大模型', default=True)
    base_url = fields.Char('接口地址', default='https://ark.cn-beijing.volces.com/api/v3')
    api_key = fields.Char('API Key')
    model = fields.Char('模型/推理接入点', default='doubao-seed-1-6-250615')
    temperature = fields.Float('温度', default=0.3, digits=(4, 2))
    timeout = fields.Integer('超时（秒）', default=30)
    auto_reply_mode = fields.Selection([
        ('off', '关闭自动客服'),
        ('draft', '仅生成草稿'),
        ('auto', '达到置信度自动发送'),
    ], string='自动客服模式', default='draft')
    auto_reply_threshold = fields.Float('自动发送置信度阈值', default=0.7, digits=(3, 2))
    cs_models = fields.Char('监听来信的模型', default='sale.order,account.move,purchase.order,project.task',
                            help='英文逗号分隔的技术模型名')
    default_tolerance = fields.Float('默认金额容差', default=1.0, digits=(16, 2))
    default_days_window = fields.Integer('默认时间窗口（天）', default=7)
    test_result = fields.Text('测试结果', readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ICP = self.env['ir.config_parameter'].sudo()
        values = {key: ICP.get_str(param) for key, param in PARAMS.items()}
        if 'enabled' in fields_list:
            res['enabled'] = values['enabled'] in ('1', 'True', 'true')
        if 'base_url' in fields_list and values['base_url']:
            res['base_url'] = values['base_url']
        if 'api_key' in fields_list and values['api_key']:
            res['api_key'] = values['api_key']
        if 'model' in fields_list and values['model']:
            res['model'] = values['model']
        for key in ('temperature', 'auto_reply_threshold', 'default_tolerance'):
            if key in fields_list and values[key]:
                try:
                    res[key] = float(values[key])
                except ValueError:
                    pass
        for key in ('timeout', 'default_days_window'):
            if key in fields_list and values[key]:
                try:
                    res[key] = int(float(values[key]))
                except ValueError:
                    pass
        if 'auto_reply_mode' in fields_list and values['auto_reply_mode']:
            res['auto_reply_mode'] = values['auto_reply_mode']
        if 'cs_models' in fields_list and values['cs_models']:
            res['cs_models'] = values['cs_models']
        return res

    def execute(self):
        self.ensure_one()
        ICP = self.env['ir.config_parameter'].sudo()
        ICP.set_str(PARAMS['enabled'], '1' if self.enabled else '0')
        ICP.set_str(PARAMS['base_url'], self.base_url or '')
        ICP.set_str(PARAMS['api_key'], self.api_key or '')
        ICP.set_str(PARAMS['model'], self.model or '')
        ICP.set_str(PARAMS['temperature'], str(self.temperature or 0.3))
        ICP.set_str(PARAMS['timeout'], str(self.timeout or 30))
        ICP.set_str(PARAMS['auto_reply_mode'], self.auto_reply_mode or 'draft')
        ICP.set_str(PARAMS['auto_reply_threshold'], str(self.auto_reply_threshold or 0.7))
        ICP.set_str(PARAMS['cs_models'], self.cs_models or '')
        ICP.set_str(PARAMS['default_tolerance'], str(self.default_tolerance or 1.0))
        ICP.set_str(PARAMS['default_days_window'], str(self.default_days_window or 7))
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
        ICP = self.env['ir.config_parameter'].sudo()
        ICP.set_str(PARAMS['base_url'], self.base_url or '')
        ICP.set_str(PARAMS['api_key'], self.api_key or '')
        ICP.set_str(PARAMS['model'], self.model or '')
        ICP.set_str(PARAMS['enabled'], '1' if self.enabled else '0')
        ICP.set_str(PARAMS['timeout'], str(self.timeout or 30))
        reply = self.env['doubao.ai.service']._chat([
            {'role': 'user', 'content': '只回复两个字：你好'},
        ], max_tokens=20)
        self.test_result = ('连接成功，模型返回：%s' % reply) if reply else \
            '连接失败：请检查接口地址、API Key、模型名与网络（详见服务器日志）。'
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'doubao.ai.settings',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
