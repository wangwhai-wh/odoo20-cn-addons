# -*- coding: utf-8 -*-
import base64
import csv
import io
import re

from odoo import fields, models
from odoo.exceptions import UserError

TIME_PATTERNS = ('%Y-%m-%d %H:%M:%S', '%Y/%m/%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y/%m/%d %H:%M')


def _clean(text):
    return (text or '').replace('\ufeff', '').strip().strip('"').strip("'").strip()


def _parse_amount(text):
    text = _clean(text).replace('¥', '').replace('￥', '').replace(',', '').replace(' ', '')
    text = re.sub(r'[^\d.\-]', '', text)
    try:
        return float(text)
    except ValueError:
        return 0.0


def _parse_time(text):
    text = _clean(text)
    for pattern in TIME_PATTERNS:
        try:
            from datetime import datetime
            return datetime.strptime(text, pattern)
        except ValueError:
            continue
    return False


def _file_bytes(value):
    """v20 读 Binary 可能拿到 BinaryValue 包装对象（已解码），也可能拿到 base64 字符串。"""
    if value is None:
        return b''
    if hasattr(value, 'content'):
        return value.content
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        try:
            return base64.b64decode(value)
        except Exception:
            return value.encode('utf-8')
    return b''


def _find_col(header, keywords, exact_first=None):
    """按关键词找列下标：先精确命中，再包含匹配。"""
    if exact_first:
        for kw in exact_first:
            for idx, cell in enumerate(header):
                if _clean(cell) == kw:
                    return idx
    for kw in keywords:
        for idx, cell in enumerate(header):
            if kw in _clean(cell):
                return idx
    return -1


class CnPaymentImportWizard(models.TransientModel):
    _name = 'cn.payment.import.wizard'
    _description = '导入支付宝/微信对账单'

    channel_id = fields.Many2one('cn.pay.channel', string='收款渠道', required=True)
    file = fields.Binary(string='账单文件（CSV）', required=True)
    file_name = fields.Char(string='文件名')
    encoding = fields.Selection([
        ('gbk', 'GBK（支付宝账单默认）'),
        ('utf-8-sig', 'UTF-8（微信账单默认）'),
        ('utf-8', 'UTF-8 无 BOM'),
    ], string='文件编码', default='gbk', required=True)
    statement_id = fields.Many2one('cn.payment.statement', string='生成的对账单', readonly=True)
    imported_count = fields.Integer(string='导入行数', readonly=True)
    message = fields.Text(string='结果', readonly=True)

    def action_import(self):
        self.ensure_one()
        if not self.file:
            raise UserError('请先选择账单文件。')
        raw = _file_bytes(self.file)
        try:
            text = raw.decode(self.encoding, errors='ignore')
        except LookupError:
            raise UserError('不支持的编码：%s' % self.encoding)
        reader = csv.reader(io.StringIO(text))
        rows = [row for row in reader if any(_clean(c) for c in row)]
        if not rows:
            raise UserError('账单文件是空的。')

        header, header_idx = None, -1
        for idx, row in enumerate(rows[:30]):
            joined = ','.join(_clean(c) for c in row)
            if ('金额' in joined) and ('时间' in joined or '交易号' in joined):
                header, header_idx = row, idx
                break
        if header is None:
            raise UserError('没有识别到表头（需要包含「交易号/交易时间」和「金额」列）。请确认导出的是支付宝或微信的账单明细 CSV。')

        col_trade = _find_col(header, ('交易号', '交易单号', '微信订单号', '商户订单号'))
        col_time = _find_col(header, ('交易时间', '创建时间', '完成时间', '时间'))
        col_amount = _find_col(header, ('金额',), exact_first=('订单金额', '应结订单金额', '金额(元)', '金额（元）'))
        col_fee = _find_col(header, ('手续费', '服务费'))
        col_party = _find_col(header, ('付款方', '对方', '用户'))
        col_desc = _find_col(header, ('商品', '备注', '说明'))
        if col_amount < 0:
            raise UserError('没有识别到「金额」列。')

        values = []
        for row in rows[header_idx + 1:]:
            amount = _parse_amount(row[col_amount] if col_amount < len(row) else '')
            if not amount:
                continue
            values.append({
                'trade_no': _clean(row[col_trade]) if 0 <= col_trade < len(row) else '',
                'pay_time': _parse_time(row[col_time]) if 0 <= col_time < len(row) else False,
                'amount': amount,
                'fee': _parse_amount(row[col_fee]) if 0 <= col_fee < len(row) else 0.0,
                'counterparty': _clean(row[col_party])[:120] if 0 <= col_party < len(row) else '',
                'description': _clean(row[col_desc])[:200] if 0 <= col_desc < len(row) else '',
                'raw_line': ','.join(row)[:2000],
            })
        if not values:
            raise UserError('表头识别到了，但没有解析出任何有效金额行。请检查文件是否为账单明细（不是汇总页）。')

        line_model = self.env['cn.payment.statement.line']
        dates = [v['pay_time'] for v in values if v['pay_time']]
        statement = self.env['cn.payment.statement'].create({
            'channel_id': self.channel_id.id,
            'file': base64.b64encode(raw).decode(),
            'file_name': self.file_name,
            'date_from': min(dates).date() if dates else False,
            'date_to': max(dates).date() if dates else False,
        })
        for vals in values:
            vals['statement_id'] = statement.id
            line_model.create(vals)
        statement.action_auto_match()
        self.write({
            'statement_id': statement.id,
            'imported_count': len(values),
            'message': '导入 %s 行，自动匹配 %s 行，未匹配 %s 行，账单金额合计 %s。' % (
                len(values),
                len(statement.line_ids.filtered(lambda l: l.state == 'matched')),
                len(statement.line_ids.filtered(lambda l: l.state == 'unmatched')),
                statement.total_amount,
            ),
        })
        return {
            'type': 'ir.actions.act_window',
            'name': '对账单',
            'res_model': 'cn.payment.statement',
            'res_id': statement.id,
            'view_mode': 'form',
            'target': 'current',
        }
