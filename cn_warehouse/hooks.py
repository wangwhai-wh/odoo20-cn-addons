# -*- coding: utf-8 -*-
import logging

_logger = logging.getLogger(__name__)

# 三仓布局定义：来料仓两步收货（收货待检 → 来料入库），半成品仓 / 成品仓一步收货
SPECS = [
    {
        'xmlkey': 'rm',
        'code': 'RM',
        'name': '来料仓',
        'stock_name': '来料入库',
        'input_name': '收货待检',
        'output_name': '出库暂存',
        'reception': 'two_steps',
        'delivery': 'ship_only',
    },
    {
        'xmlkey': 'sfg',
        'code': 'SFG',
        'name': '半成品仓',
        'stock_name': '半成品存放',
        'input_name': '收货暂存',
        'output_name': '出库暂存',
        'reception': 'one_step',
        'delivery': 'ship_only',
    },
    {
        'xmlkey': 'fg',
        'code': 'FG',
        'name': '成品仓',
        'stock_name': '成品存放',
        'input_name': '收货暂存',
        'output_name': '出库暂存',
        'reception': 'one_step',
        'delivery': 'ship_only',
    },
]


def _get_or_create_warehouse(env, spec):
    """按仓库编码取仓库；不存在则按规格新建（Odoo 原生生成库位树与四类作业类型）。"""
    Warehouse = env['stock.warehouse']
    wh = Warehouse.search(
        [('code', '=', spec['code']), ('company_id', '=', env.company.id)], limit=1)
    if wh:
        if wh.reception_steps != spec['reception']:
            wh.reception_steps = spec['reception']
        return wh, False
    wh = Warehouse.create({
        'name': spec['name'],
        'code': spec['code'],
        'company_id': env.company.id,
        'reception_steps': spec['reception'],
        'delivery_steps': spec['delivery'],
    })
    return wh, True


def _walk_locations(location):
    """深度遍历库位树（含自身以外的子库位）。"""
    for child in location.child_ids:
        yield child
        for sub in _walk_locations(child):
            yield sub


# 默认英文库位名 -> 中文口径（Stock / Input / Output 由仓库规格单独给名）
LOC_NAME_MAP = {
    'Quality Control': '质检区',
    'Pre-Production': '生产前暂存',
    'Post-Production': '生产后暂存',
    'Packing Zone': '打包区',
    'Pack': '打包区',
}

# 一步收货 / 一步发货用不到的中间作业类型，安装后停用，避免作业看板串味
UNUSED_TYPE_NAMES = (
    'Pick', 'Pack', 'Quality Control', 'Cross Dock',
    'Pick Components', 'Store Finished Product',
)


def _apply_names(env, wh, spec):
    """把 Odoo 默认英文库位名/作业类型名改成中文本地口径。"""
    prefix = spec['name']
    wh.view_location_id.name = prefix
    wh.lot_stock_id.name = spec['stock_name']

    if wh.wh_input_stock_loc_id:
        wh.wh_input_stock_loc_id.name = spec['input_name']
    if wh.wh_output_stock_loc_id:
        wh.wh_output_stock_loc_id.name = spec['output_name']
    if wh.wh_pack_stock_loc_id:
        wh.wh_pack_stock_loc_id.name = '打包区'

    # 含已归档库位一起改名（子库位在 active_test 下会被过滤掉，需显式关闭）
    locs = env['stock.location'].with_context(active_test=False).search(
        [('warehouse_id', '=', wh.id)])
    for loc in locs:
        new_name = LOC_NAME_MAP.get(loc.name)
        if new_name and loc.name != new_name:
            loc.name = new_name

    if wh.in_type_id:
        wh.in_type_id.name = '%s：收货' % prefix
        # 两步收货：收货只到「收货待检」，再走「来料入库」作业进存放库位
        dest = wh.wh_input_stock_loc_id if wh.reception_steps == 'two_steps' else wh.lot_stock_id
        if dest:
            wh.in_type_id.default_location_dest_id = dest
    if wh.int_type_id:
        wh.int_type_id.name = '%s：内部调拨' % prefix
        wh.int_type_id.default_location_src_id = wh.lot_stock_id
        wh.int_type_id.default_location_dest_id = wh.lot_stock_id
    if wh.out_type_id:
        wh.out_type_id.name = '%s：发货' % prefix
        wh.out_type_id.default_location_src_id = wh.lot_stock_id
    if wh.manu_type_id:
        wh.manu_type_id.name = '%s：生产入库' % prefix
        wh.manu_type_id.default_location_src_id = wh.lot_stock_id
        wh.manu_type_id.default_location_dest_id = wh.lot_stock_id

    # 收货待检 → 存放库位 的那一步：来料仓是「来料入库」，半成品/成品仓一步到货不需要
    for ptype in env['stock.picking.type'].search([
            ('warehouse_id', '=', wh.id), ('code', '=', 'internal')]):
        if ptype.name in UNUSED_TYPE_NAMES and ptype.active:
            ptype.active = False
        elif ptype.name == 'Storage':
            if wh.reception_steps == 'two_steps' and ptype.default_location_src_id == wh.wh_input_stock_loc_id:
                ptype.name = '%s：来料入库' % prefix
                ptype.default_location_dest_id = wh.lot_stock_id
            elif ptype.active:
                ptype.active = False


def _bind_xmlids(env, wh, spec):
    """固定外部标识，供二开与 MES 直接 env.ref 引用。"""
    key = spec['xmlkey']
    data = [
        ('cn_warehouse.wh_%s' % key, wh),
        ('cn_warehouse.loc_%s_view' % key, wh.view_location_id),
        ('cn_warehouse.loc_%s_stock' % key, wh.lot_stock_id),
    ]
    if wh.wh_input_stock_loc_id:
        data.append(('cn_warehouse.loc_%s_input' % key, wh.wh_input_stock_loc_id))
    if wh.wh_output_stock_loc_id:
        data.append(('cn_warehouse.loc_%s_output' % key, wh.wh_output_stock_loc_id))
    for suffix, rec in (
        ('in', wh.in_type_id),
        ('int', wh.int_type_id),
        ('out', wh.out_type_id),
        ('manuf', wh.manu_type_id),
    ):
        if rec:
            data.append(('cn_warehouse.pt_%s_%s' % (key, suffix), rec))

    vals = []
    for xml_id, record in data:
        module, name = xml_id.split('.', 1)
        vals.append({
            'xml_id': xml_id,
            'record': record,
            'noupdate': True,
            'module': module,
            'name': name,
        })
    env['ir.model.data']._update_xmlids(vals, update=True)


def sync_layout(env):
    """幂等同步三仓布局，可反复执行（安装、升级、手工修数据后均可再跑）。"""
    created = []
    for spec in SPECS:
        wh, is_new = _get_or_create_warehouse(env, spec)
        _apply_names(env, wh, spec)
        _bind_xmlids(env, wh, spec)
        created.append('%s(%s)' % (spec['name'], '新建' if is_new else '复用'))
    _logger.info('cn_warehouse: 三仓布局已就绪 -> %s', '、'.join(created))
    return created


def post_init_hook(env):
    """安装时一次性铺好来料仓 / 半成品仓 / 成品仓及其存放库位。"""
    sync_layout(env)
