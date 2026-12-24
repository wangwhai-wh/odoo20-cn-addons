# -*- coding: utf-8 -*-
from odoo import api, fields, models

from . import seo_utils


def _default_website(env):
    try:
        return env['website'].get_current_website()
    except Exception:  # 后台无 request 上下文时退化为第一个网站
        return env['website'].search([], limit=1)


class CnSeoKeyword(models.Model):
    _name = 'cn.seo.keyword'
    _description = 'SEO 关键词'
    _order = 'priority, name'

    name = fields.Char('关键词', required=True, index=True, help='页面要抢的词，建议一个页面一个主词')
    website_id = fields.Many2one(
        'website', '网站', required=True, index=True,
        default=lambda self: _default_website(self.env),
    )
    intent = fields.Selection([
        ('brand', '品牌词'),
        ('product', '产品/品类词'),
        ('longtail', '长尾词'),
        ('question', '问答词（AEO/GEO）'),
        ('local', '地域词'),
    ], string='词的意图', default='product', required=True,
        help='问答词用于生成式引擎：客户会直接问 AI「XX 怎么选」，这类词决定是否被引用')
    priority = fields.Selection([
        ('1', '高'),
        ('2', '中'),
        ('3', '低'),
    ], string='优先级', default='2', required=True)
    monthly_volume = fields.Integer('月搜索量参考', help='手工填第三方工具（百度指数 / 5118 / 站长工具）看到的量级')
    ai_target = fields.Boolean('面向生成式引擎', default=True,
                               help='勾选后该词会进入 GEO 体检口径：页面是否有问答式内容')
    page_ids = fields.Many2many(
        'website.page', 'cn_seo_keyword_page_rel', 'keyword_id', 'page_id',
        string='目标页面',
    )
    page_count = fields.Integer('覆盖页面数', compute='_compute_exposure')
    title_hits = fields.Integer('标题命中页数', compute='_compute_exposure')
    coverage_rate = fields.Float('标题覆盖率 %', compute='_compute_exposure', digits=(5, 1))
    exposure_level = fields.Selection([
        ('good', '已铺开'),
        ('partial', '部分覆盖'),
        ('none', '未落地'),
    ], string='曝光状态', compute='_compute_exposure')
    note = fields.Text('备注')
    active = fields.Boolean('启用', default=True)

    @api.depends('name', 'page_ids', 'page_ids.website_meta_title', 'page_ids.name')
    def _compute_exposure(self):
        for kw in self:
            pages = kw.page_ids.sudo()
            kw.page_count = len(pages)
            hits = 0
            for page in pages:
                title = page.website_meta_title or page.name or ''
                if seo_utils.hit(title, kw.name):
                    hits += 1
            kw.title_hits = hits
            kw.coverage_rate = round(hits * 100.0 / len(pages), 1) if pages else 0.0
            if not pages:
                kw.exposure_level = 'none'
            elif hits == len(pages):
                kw.exposure_level = 'good'
            else:
                kw.exposure_level = 'partial'

    def action_open_pages(self):
        """从关键词跳到他覆盖的页面。"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': '关键词「%s」覆盖的页面' % self.name,
            'res_model': 'website.page',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.page_ids.ids)],
            'context': {'create': False},
        }

    def action_bind_pages_by_name(self):
        """按「页面标题/名称包含关键词」自动把页面挂到本关键词上，省手工勾选。"""
        for kw in self:
            Page = self.env['website.page'].sudo()
            pages = Page.search(Page._cn_domain_for_website(kw.website_id) + [
                ('view_id', '!=', False),
            ])
            matched = pages.filtered(
                lambda p, k=kw: seo_utils.hit(p.website_meta_title or p.name or '', k.name)
                or seo_utils.hit(p.website_meta_description or '', k.name)
            )
            if matched:
                kw.page_ids = [(4, page.id) for page in matched]
        return True
