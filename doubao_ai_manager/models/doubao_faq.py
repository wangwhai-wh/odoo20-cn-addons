# -*- coding: utf-8 -*-
from odoo import fields, models


class DoubaoFaq(models.Model):
    _name = 'doubao.faq'
    _description = 'AI 客服知识库'
    _order = 'sequence, id'

    name = fields.Char('标题', required=True)
    question = fields.Char('标准问法', required=True, help='客户常见问法的标准表述')
    answer = fields.Html('标准答复', required=True)
    keywords = fields.Char('触发关键词', help='英文逗号分隔，命中任一即视为相关')
    category = fields.Char('分类')
    sequence = fields.Integer('排序', default=10)
    active = fields.Boolean('启用', default=True)
    hit_count = fields.Integer('命中次数', default=0, readonly=True, copy=False)
    company_id = fields.Many2one('res.company', '公司', default=lambda self: self.env.company)

    def action_mark_hit(self):
        for faq in self:
            faq.hit_count += 1
