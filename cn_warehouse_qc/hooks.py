# -*- coding: utf-8 -*-
import logging

_logger = logging.getLogger(__name__)

NC_WAREHOUSE = {
    'code': 'NC',
    'name': '不良品仓',
    'stock_name': '待判定',
    'reception': 'one_step',
    'delivery': 'ship_only',
}


def _bind(env, xml_id, record):
    module, name = xml_id.split('.', 1)
    env['ir.model.data']._update_xmlids([{
        'xml_id': xml_id, 'record': record, 'noupdate': True,
        'module': module, 'name': name,
    }], update=True)


def _ensure_location(env, parent, name, usage='internal'):
    Loc = env['stock.location']
    rec = Loc.with_context(active_test=False).search(
        [('name', '=', name), ('location_id', '=', parent.id)], limit=1)
    if rec:
        if not rec.active:
            rec.active = True
        return rec
    return Loc.create({
        'name': name,
        'usage': usage,
        'location_id': parent.id,
        'company_id': env.company.id,
    })


def _ensure_sequence(env, code, name, prefix):
    """为不良品作业类型补一套单号序列（Odoo 20 建作业类型不会自动建序列）。"""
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


def _ensure_picking_type(env, wh, name, code, src, dest):
    PT = env['stock.picking.type']
    rec = PT.with_context(active_test=False).search([
        ('name', '=', name), ('warehouse_id', '=', wh.id)], limit=1)
    if not rec:
        rec = PT.create({
            'name': name,
            'code': code,
            'warehouse_id': wh.id,
            'company_id': env.company.id,
            'default_location_src_id': src.id,
            'default_location_dest_id': dest.id,
        })
    else:
        rec.write({
            'default_location_src_id': src.id,
            'default_location_dest_id': dest.id,
        })
        if not rec.active:
            rec.active = True
    return rec


def sync_quality_layout(env):
    """幂等铺出不良品仓（NC）与三个处置库位、退供应商作业类型、报废虚拟库位。"""
    Warehouse = env['stock.warehouse']
    wh = Warehouse.search(
        [('code', '=', NC_WAREHOUSE['code']), ('company_id', '=', env.company.id)], limit=1)
    if not wh:
        wh = Warehouse.create({
            'name': NC_WAREHOUSE['name'],
            'code': NC_WAREHOUSE['code'],
            'company_id': env.company.id,
            'reception_steps': NC_WAREHOUSE['reception'],
            'delivery_steps': NC_WAREHOUSE['delivery'],
        })
    wh.view_location_id.name = NC_WAREHOUSE['name']
    wh.lot_stock_id.name = NC_WAREHOUSE['stock_name']

    parent = wh.view_location_id
    ret_loc = _ensure_location(env, parent, '退货待发')
    scrap_loc = _ensure_location(env, parent, '报废待批')

    vendors = env.ref('stock.stock_location_suppliers')
    customers = env.ref('stock.stock_location_customers')

    in_type = _ensure_picking_type(
        env, wh, '不良品仓：收货', 'incoming', vendors, wh.lot_stock_id)
    in_type.name = '不良品仓：收货'
    ret_type = _ensure_picking_type(
        env, wh, '不良品仓：退供应商', 'outgoing', ret_loc, vendors)
    ret_type.name = '不良品仓：退供应商'
    ret_type.write({
        'default_location_src_id': ret_loc.id,
        'default_location_dest_id': vendors.id,
    })

    if wh.int_type_id:
        wh.int_type_id.name = '不良品仓：内部调拨'
        wh.int_type_id.default_location_src_id = wh.lot_stock_id
        wh.int_type_id.default_location_dest_id = wh.lot_stock_id
    if wh.out_type_id:
        wh.out_type_id.name = '不良品仓：发货'
        wh.out_type_id.default_location_src_id = wh.lot_stock_id
        wh.out_type_id.default_location_dest_id = customers.id
    if wh.manu_type_id and wh.manu_type_id.active:
        wh.manu_type_id.active = False

    # 作业类型单号序列（NC/IN、NC/RET、NC/INT、NC/OUT）
    for pt, code, seq_name, prefix in (
            (in_type, 'cn_warehouse_qc.pt_nc_in', '不良品仓收货单', 'NC/IN/'),
            (ret_type, 'cn_warehouse_qc.pt_nc_return', '不良品仓退供应商单', 'NC/RET/'),
            (wh.int_type_id, 'cn_warehouse_qc.pt_nc_int', '不良品仓内部调拨单', 'NC/INT/'),
            (wh.out_type_id, 'cn_warehouse_qc.pt_nc_out', '不良品仓发货单', 'NC/OUT/'),
    ):
        if not pt:
            continue
        seq = _ensure_sequence(env, code, seq_name, prefix)
        if pt.sequence_id != seq:
            pt.sequence_id = seq

    # 报废虚拟库位（usage=inventory），报废移动落到这里，不进可用库存
    virtual = env['stock.location'].with_context(active_test=False).search(
        [('name', '=', '报废销毁'), ('usage', '=', 'inventory')], limit=1)
    if not virtual:
        virtual = env['stock.location'].create({
            'name': '报废销毁',
            'usage': 'inventory',
            'company_id': env.company.id,
        })

    for xml_id, rec in (
        ('cn_warehouse_qc.wh_nc', wh),
        ('cn_warehouse_qc.loc_nc_stock', wh.lot_stock_id),
        ('cn_warehouse_qc.loc_nc_return', ret_loc),
        ('cn_warehouse_qc.loc_nc_scrap', scrap_loc),
        ('cn_warehouse_qc.pt_nc_in', in_type),
        ('cn_warehouse_qc.pt_nc_return', ret_type),
        ('cn_warehouse_qc.pt_nc_int', wh.int_type_id),
        ('cn_warehouse_qc.loc_scrap_virtual', virtual),
    ):
        if rec:
            _bind(env, xml_id, rec)

    _logger.info('cn_warehouse_qc: 不良品仓布局已就绪（待判定/退货待发/报废待批 + 退供应商作业）')
    return True


def post_init_hook(env):
    sync_quality_layout(env)
