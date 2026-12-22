# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError

# 损益类科目类型（参与利润表取数的范围）
PL_ACCOUNT_TYPES = (
    'income', 'income_other',
    'expense', 'expense_direct_cost', 'expense_depreciation',
)

# 五类损益 + 其他综合收益
PL_CATEGORIES = [
    ('op', '经营'),
    ('inv', '投资'),
    ('fin', '筹资'),
    ('tax', '所得税费用'),
    ('disc', '终止经营'),
    ('oci', '其他综合收益'),
    ('total', '合计/其中项'),
]


class CnPlLine(models.Model):
    """利润表项目（行定义 + 分析填列取数规则）。

    新准则（财会〔2026〕11号）把损益分成经营/投资/筹资/所得税费用/终止经营五类，
    一张利润表不再是「按科目余额取数」，而是「按行定义 + 科目/凭证行归类」分析填列：
    明细项靠取数规则（科目前缀、科目区间、名称关键字）或科目/凭证行上的归类字段取值，
    合计项靠公式（可引用项目代码、CAT(类别)、EQUITY()）。
    """
    _name = 'cn.pl.line'
    _description = '利润表项目（新列报准则五类·分析填列规则）'
    _order = 'sequence, id'

    name = fields.Char(string='项目名称', required=True)
    code = fields.Char(string='项目代码', required=True,
                       help='行内唯一码，合计公式据此引用，例如 OP_REV、T_OP。')
    sequence = fields.Integer(string='行次', default=10)
    category = fields.Selection(PL_CATEGORIES, string='损益类别', required=True, default='op')
    line_type = fields.Selection(
        [('item', '明细项（取数）'), ('total', '合计项（公式）'), ('memo', '其中项（公式）')],
        string='行类型', required=True, default='item',
        help='明细项按科目/凭证行取数；合计项与其中项按公式计算。')
    sign = fields.Selection([('plus', '加项'), ('minus', '减项')], string='方向',
                            required=True, default='plus',
                            help='决定该行对类别合计是加还是减；报表上金额仍以正数列示。')
    formula = fields.Char(string='合计公式',
                          help='引用项目代码与 CAT(类别)、EQUITY()，例如 CAT(op)+CAT(inv)、T_PBT-CAT(tax)。')

    balance_mode = fields.Selection(
        [('credit', '贷方发生额（收益类）'),
         ('debit', '借方发生额（成本费用类）'),
         ('net', '借贷净额（贷正借负）')],
        string='取数方向', default='credit')

    account_prefixes = fields.Char(string='科目前缀',
                                   help='逗号分隔，科目编码以任一前缀开头即命中，例如 6001,6051。')
    account_from = fields.Char(string='科目起')
    account_to = fields.Char(string='科目止')
    account_keywords = fields.Char(string='名称关键字',
                                   help='逗号分隔，科目名称含任一关键字即命中，例如 主营业务收入,其他业务收入。')
    legacy_bucket = fields.Char(string='旧口径类别码',
                                help='兼容模块早期按类别代码归集的结果，例如 op_rev、interest_exp。')
    equity_method = fields.Boolean(string='权益法核算的投资收益',
                                   help='用于「经营利润及以权益法核算的投资产生的收益」其中项。')
    skip_total = fields.Boolean(string='不计入类别合计（其中项）',
                                help='勾选后本行金额照常列示，但不参与经营/投资等类别合计，避免其中项被重复计算。')
    match_priority = fields.Integer(string='匹配优先级', default=0,
                                    help='数值越大越先参与科目匹配；用于「权益法投资收益」这类需要先于同前缀科目命中的行。')

    bold = fields.Boolean(string='加粗显示')
    note = fields.Char(string='说明')
    active = fields.Boolean(string='启用', default=True)

    _code_uniq = models.Constraint('UNIQUE(code)', '项目代码不能重复。')

    @api.constrains('line_type', 'formula', 'account_prefixes', 'account_keywords',
                    'account_from', 'account_to')
    def _check_rule(self):
        for line in self:
            if line.line_type in ('total', 'memo'):
                if not line.formula:
                    raise ValidationError('合计项「%s」必须填写公式。' % line.name)
            else:
                if not (line.account_prefixes or line.account_keywords
                        or (line.account_from and line.account_to)):
                    raise ValidationError(
                        '明细项「%s」至少要有一条取数规则（科目前缀 / 科目区间 / 名称关键字）。'
                        % line.name)

    def _cn_match(self, code, name, low):
        """判断科目是否命中本行的取数规则。"""
        self.ensure_one()
        prefixes = [p.strip() for p in (self.account_prefixes or '').split(',') if p.strip()]
        if prefixes and any(code.startswith(p) for p in prefixes):
            return True
        frm = (self.account_from or '').strip()
        to = (self.account_to or '').strip()
        if frm and to and frm <= code <= to:
            return True
        words = [w.strip() for w in (self.account_keywords or '').split(',') if w.strip()]
        if words and any(w.lower() in low for w in words):
            return True
        return False

    def _cn_template(self):
        """供科目/凭证行选取的显示名。"""
        self.ensure_one()
        return '%s %s' % (self.code or '', self.name or '')
