# -*- coding: utf-8 -*-
import re
from odoo import api, fields, models

# GS1 条码头，例如 ]C1（Code128）、]Q3、]d2，扫码枪按 GS1 模式输出时带这个前缀
GS1_HEAD = re.compile(r'^\][A-Za-z0-9]{2}')


class MesScannerProfile(models.Model):
    _name = 'mes.scanner.profile'
    _description = '扫码枪适配配置'
    _order = 'sequence, id'

    name = fields.Char(string='配置名称', required=True, default='默认扫码枪')
    sequence = fields.Integer(string='顺序', default=10)
    active = fields.Boolean(string='启用', default=True)
    user_ids = fields.Many2many('res.users', string='适用人员',
                                help='留空表示作为全员默认配置；指定人员时，这些人员优先使用本配置')
    company_id = fields.Many2one('res.company', string='公司',
                                 default=lambda self: self.env.company)

    # ------------------------------------------------------------------
    # 条码清洗：不同品牌扫码枪的前后缀/大小写/换行差异在这里抹平
    # ------------------------------------------------------------------
    strip_whitespace = fields.Boolean(string='去掉空格与换行', default=True,
                                      help='很多扫码枪会带回车/换行或中间空格，勾上后自动清理')
    strip_gs1 = fields.Boolean(string='去掉 GS1 前缀', default=True,
                               help='去掉 ]C1、]Q3 等 GS1 应用标识头，以及 FNC1 分隔符')
    prefix = fields.Char(string='固定前缀（自动去掉）',
                         help='例：扫码枪被设置成在码前加 "P-"，填 P- 即可')
    suffix = fields.Char(string='固定后缀（自动去掉）',
                         help='例：某些枪在码尾补 "\\r\\n" 或固定字符')
    uppercase = fields.Boolean(string='统一转大写', default=False,
                               help='产品条码里含小写字母时不要勾选')
    min_length = fields.Integer(string='最短有效长度', default=4,
                                help='短于这个长度视为扫漏，直接拦下，不再去库里匹配')

    # ------------------------------------------------------------------
    # 自动提交：有回车的枪按回车提交，没有回车的枪按"停止输入"判定
    # ------------------------------------------------------------------
    auto_submit = fields.Boolean(string='扫完自动提交', default=True,
                                 help='扫到码立即过站，不用再点「扫描过站」按钮')
    settle_ms = fields.Integer(string='静默判定（毫秒）', default=150,
                               help='没有回车型号的扫码枪：停止输入超过这个时间就认为一码扫完。'
                                    '手输条码时建议调大（如 600）')
    dedup_seconds = fields.Integer(string='重复码忽略（秒）', default=3,
                                   help='同一人、同一码在这个时间内重复上来直接忽略，'
                                        '防止扫码枪连击或扳机抖动导致重复过站')

    # ------------------------------------------------------------------
    # 自动适配工序：多工序岗位不用每次手选工序
    # ------------------------------------------------------------------
    auto_process = fields.Boolean(string='自动匹配工序', default=True,
                                  help='扫到产品码后，自动取该订单「本岗位范围内、第一道待过工序」，'
                                       '已过站的工序会自动跳到下一道')
    default_workstation_id = fields.Many2one('mes.workstation', string='默认岗位',
                                             help='扫码台没选岗位时用它')
    default_process_id = fields.Many2one('mes.process', string='默认工序',
                                         help='关掉自动匹配工序时，用它作为默认工序')

    # ------------------------------------------------------------------
    # 现场反馈
    # ------------------------------------------------------------------
    sound = fields.Boolean(string='声音提示', default=True,
                           help='成功一声短鸣，拦截两声低鸣；车间嘈杂时可关掉')

    # ------------------------------------------------------------------
    @api.model
    def _profile_for_user(self, user=None):
        """取该用户应使用的配置：指定人员的优先，其次全员默认。"""
        user = user or self.env.user
        Profile = self.sudo()
        profile = Profile.search([('user_ids', 'in', user.id)], limit=1)
        if not profile:
            profile = Profile.search([], limit=1)
        return profile

    def _normalize(self, raw):
        """把扫码枪扫进来的原始字符串清洗成真正的条码。"""
        self.ensure_one()
        code = raw or ''
        if self.strip_whitespace:
            code = ''.join(code.split())
        if self.strip_gs1:
            code = GS1_HEAD.sub('', code).replace('\x1d', '')
        if self.prefix and code.startswith(self.prefix):
            code = code[len(self.prefix):]
        if self.suffix and code.endswith(self.suffix):
            code = code[: -len(self.suffix)]
        code = code.strip()
        if self.uppercase:
            code = code.upper()
        return code