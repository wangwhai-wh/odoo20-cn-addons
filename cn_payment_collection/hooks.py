# -*- coding: utf-8 -*-


def post_init_hook(env):
    """安装后给默认渠道补上收款日记账，避免第一次收款就报「没有配置日记账」。"""
    channels = env['cn.pay.channel'].search([('journal_id', '=', False)])
    for channel in channels:
        journal_type = 'cash' if channel.code == 'cash' else 'bank'
        journal = env['account.journal'].search([
            ('type', '=', journal_type),
            ('company_id', '=', channel.company_id.id),
        ], limit=1)
        if journal:
            channel.journal_id = journal
