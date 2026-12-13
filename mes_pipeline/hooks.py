# -*- coding: utf-8 -*-
import logging

from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)

# 27 道工序的默认名称（技术部可随时在「工序与岗位」里改名）
DEFAULT_PROCESSES = [
    '下料', '冲压', '折弯', '焊接', '打磨', '清洗', '喷涂', '烘干', '预装',
    '部件装配', '总成装配', '紧固', '接线', '检测一', '调试', '老化',
    '检测二', '密封', '注液', '包装', '贴标', '称重', '外观检验',
    '功能测试', '终检', '装箱', '入库',
]


def post_init_hook(env):
    """首次安装：建 27 道工序 + 27 个岗位（一一对应），并把 admin 放入所有岗位便于试用。"""
    Process = env['mes.process']
    Workstation = env['mes.workstation']
    exists = Process.search_count([])
    if exists:
        _logger.info('mes_pipeline: 已有 %s 道工序，跳过初始化', exists)
        return
    admin = env.ref('base.user_admin')
    for idx, name in enumerate(DEFAULT_PROCESSES, start=1):
        process = Process.create({
            'code': 'OP%02d' % idx,
            'name': name,
            'sequence': idx * 10,
            'description': '%s：按技术部下发的工艺指南作业，完成后扫码过站。' % name,
        })
        Workstation.create({
            'code': 'WS%02d' % idx,
            'name': '岗位%02d-%s' % (idx, name),
            'process_ids': [(6, 0, process.ids)],
            'user_ids': [(6, 0, admin.ids)],
        })
    _logger.info('mes_pipeline: 已初始化 27 道工序与 27 个岗位')
