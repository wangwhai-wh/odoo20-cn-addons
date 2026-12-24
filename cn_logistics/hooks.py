# -*- coding: utf-8 -*-
import logging

from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)

LINE_ROOT_NAME = '线边仓'
PT_LINE_NAME = '线边配送'


def _bind(env, xmlid, rec):
    module, name = xmlid.split('.', 1)
    env['ir.model.data']._update_xmlids([{
        'xml_id': xmlid,
        'record': rec,
        'noupdate': True,
    }], update=True)


def _ensure_location(env, parent, name, usage='internal'):
    Loc = env['stock.location'].with_context(active_test=False)
    loc = Loc.search([('name', '=', name), ('location_id', '=', parent.id),
                      ('usage', '=', usage)], limit=1)
    if not loc:
        loc = Loc.create({
            'name': name,
            'location_id': parent.id,
            'usage': usage,
            'company_id': parent.company_id.id or env.company.id,
        })
    elif not loc.active:
        loc.active = True
    return loc


def _ensure_sequence(env, code, name, prefix):
    seq = env['ir.sequence'].with_context(active_test=False).search(
        [('code', '=', code), ('company_id', '=', env.company.id)], limit=1)
    if not seq:
        seq = env['ir.sequence'].create({
            'name': name,
            'code': code,
            'prefix': prefix,
            'padding': 5,
            'company_id': env.company.id,
            'implementation': 'standard',
        })
    elif not seq.active:
        seq.active = True
    return seq


def sync_logistics_layout(env):
    """幂等：线边仓 + 每个工位线边库位 + 「线边配送」作业类型与序列"""
    wh = env['stock.warehouse'].search(
        [('company_id', '=', env.company.id), ('code', '=', 'WH')], limit=1)
    if not wh:
        wh = env['stock.warehouse'].search([('company_id', '=', env.company.id)], limit=1)
    if not wh:
        _logger.warning('cn_logistics: 未找到仓库，跳过线边布局')
        return False

    root = env['stock.location'].with_context(active_test=False).search(
        [('name', '=', LINE_ROOT_NAME), ('usage', '=', 'view'),
         ('company_id', '=', env.company.id)], limit=1)
    if not root:
        root = env['stock.location'].create({
            'name': LINE_ROOT_NAME,
            'usage': 'view',
            'company_id': env.company.id,
        })
    _bind(env, 'cn_logistics.loc_line_root', root)

    # 线边配送作业类型
    PT = env['stock.picking.type'].with_context(active_test=False)
    pt = PT.search([('name', '=', PT_LINE_NAME), ('warehouse_id', '=', wh.id)], limit=1)
    rm_stock = env.ref('cn_warehouse.loc_rm_stock', raise_if_not_found=False)
    if not pt:
        pt = PT.create({
            'name': PT_LINE_NAME,
            'code': 'internal',
            'warehouse_id': wh.id,
            'sequence_code': 'LSP',
            'company_id': env.company.id,
            'default_location_src_id': rm_stock.id if rm_stock else wh.lot_stock_id.id,
            'default_location_dest_id': root.id,
        })
    else:
        pt.write({'default_location_src_id': rm_stock.id if rm_stock else wh.lot_stock_id.id})
        if not pt.active:
            pt.active = True
    seq = _ensure_sequence(env, 'cn_logistics.pt_line_issue', '线边配送单', 'LSP')
    if pt.sequence_id != seq:
        pt.sequence_id = seq
    _bind(env, 'cn_logistics.pt_line_issue', pt)

    # 每个工位一个线边库位
    for ws in env['mes.workstation'].with_context(active_test=False).search([]):
        loc = ws.location_id
        if not loc:
            loc = _ensure_location(env, root, ws.name or ws.code or ('工位%s' % ws.id))
            ws.location_id = loc.id
        else:
            if loc.location_id != root:
                loc.location_id = root.id
            if not loc.active:
                loc.active = True
        if not ws.default_source_location_id and rm_stock:
            ws.default_source_location_id = rm_stock.id

    _logger.info('cn_logistics: 线边仓与工位库位已就绪（%s 个工位）',
                 env['mes.workstation'].search_count([]))
    return True


def post_init_hook(env):
    sync_logistics_layout(env)


