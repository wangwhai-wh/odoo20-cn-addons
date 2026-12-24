# -*- coding: utf-8 -*-
import logging

from odoo import api, fields, models

from . import seo_utils

_logger = logging.getLogger(__name__)

SCHEMA_TYPES = [
    ('WebPage', 'WebPage（普通页面）'),
    ('Article', 'Article（资讯/文章）'),
    ('FAQPage', 'FAQPage（问答页）'),
    ('Product', 'Product（产品页）'),
    ('AboutPage', 'AboutPage（关于我们）'),
    ('ContactPage', 'ContactPage（联系页）'),
    ('none', '不输出'),
]


class WebsitePage(models.Model):
    _inherit = 'website.page'

    # ---- 关键词 / 内容 ----
    seo_keyword_ids = fields.Many2many(
        'cn.seo.keyword', 'cn_seo_keyword_page_rel', 'page_id', 'keyword_id',
        string='目标关键词',
    )
    seo_primary_keyword = fields.Char('主关键词', help='本页要抢的那一个词，体检以它为准')
    seo_h1 = fields.Char('主标题 H1', help='页面唯一 H1；留空时体检会尝试从页面内容里找')
    seo_target_question = fields.Text(
        'AI 问答目标',
        help='客户会直接问生成式引擎的那句话，例如「芜湖钣金加工厂怎么选」。'
             '填了会在 llms.txt 与 FAQPage 结构化数据里出现。',
    )
    seo_summary = fields.Text('页面摘要（给 AI 读）', help='一句话说清这页能回答什么问题')

    # ---- 结构化数据 / 抓取 ----
    seo_schema_type = fields.Selection(SCHEMA_TYPES, string='结构化数据类型', default='WebPage', required=True)
    seo_canonical_url = fields.Char('Canonical 规范链接', help='留空则用系统默认 canonical')
    seo_sitemap_priority = fields.Float('Sitemap 优先级', default=0.5, help='0.0 - 1.0，首页 1.0，产品页 0.8')
    seo_sitemap_changefreq = fields.Selection([
        ('daily', '每日'),
        ('weekly', '每周'),
        ('monthly', '每月'),
        ('yearly', '每年'),
    ], string='Sitemap 更新频率', default='weekly')

    # ---- 体检结果 ----
    seo_score = fields.Integer('SEO 评分', compute='_compute_seo_score')
    seo_issues = fields.Text('体检问题', compute='_compute_seo_score')
    seo_stats = fields.Char('页面统计', compute='_compute_seo_score')
    seo_last_scan = fields.Datetime('最近体检')
    seo_notes = fields.Text('优化备注')

    # ------------------------------------------------------------------
    # 体检
    # ------------------------------------------------------------------
    def _cn_analyze(self):
        """汇总本页所有体检输入：标题、描述、关键词、正文指标。"""
        self.ensure_one()
        data = seo_utils.analyze(self.arch or '')
        keyword = (self.seo_primary_keyword
                   or (self.seo_keyword_ids[:1].name if self.seo_keyword_ids else '')
                   or (self.website_meta_keywords or '').split(',')[0].strip())
        data.update({
            'title': (self.website_meta_title or self.name or '').strip(),
            'description': (self.website_meta_description or '').strip(),
            'keyword': (keyword or '').strip(),
            'h1': (self.seo_h1 or data.get('h1') or '').strip(),
        })
        return data

    def _cn_score(self, data=None):
        """0-100 分 + 问题清单。口径写在 README「体检口径」一节，便于对账。"""
        self.ensure_one()
        data = data or self._cn_analyze()
        score = 0
        issues = []

        title, desc, keyword = data['title'], data['description'], data['keyword']
        title_len, desc_len = len(title), len(desc)

        # 1) 标题 15 分
        if not title:
            issues.append('未填写 SEO 标题（/website/info「搜索引擎优化」）')
        elif seo_utils.MIN_TITLE <= title_len <= seo_utils.MAX_TITLE:
            score += 15
        else:
            score += 8
            issues.append('标题长度 %d 字，建议 %d-%d 字' % (
                title_len, seo_utils.MIN_TITLE, seo_utils.MAX_TITLE))

        # 2) 描述 15 分
        if not desc:
            issues.append('未填写 SEO 描述')
        elif seo_utils.MIN_DESC <= desc_len <= seo_utils.MAX_DESC:
            score += 15
        else:
            score += 8
            issues.append('描述长度 %d 字，建议 %d-%d 字' % (
                desc_len, seo_utils.MIN_DESC, seo_utils.MAX_DESC))

        # 3) 关键词 8 分 + 标题命中 7 分
        if not keyword:
            issues.append('未设置主关键词')
        else:
            score += 8
            if seo_utils.hit(title, keyword):
                score += 7
            else:
                issues.append('主关键词「%s」未进标题' % keyword)
            if desc and not seo_utils.hit(desc, keyword):
                issues.append('主关键词「%s」未进描述' % keyword)

        # 4) H1 10 分
        if data['h1']:
            score += 10
        else:
            issues.append('缺少 H1 主标题')

        # 5) 可索引 10 分
        if self.website_indexed:
            score += 10
        else:
            issues.append('未勾选「Is Indexed」，搜索引擎不会收录')

        # 6) JSON-LD 10 分
        if self.seo_schema_type and self.seo_schema_type != 'none':
            score += 10
        else:
            issues.append('未启用结构化数据（JSON-LD）')

        # 7) 图片 alt 10 分（无图按半分算，避免纯文字页吃亏）
        total, alt = data['img_total'], data['img_alt']
        if total:
            score += int(round(10.0 * alt / total))
            if alt < total:
                issues.append('图片 alt 缺失：%d/%d 张已填' % (alt, total))
        else:
            score += 5

        # 8) 正文体量 10 分
        chars = data['char_count']
        if chars >= seo_utils.MIN_BODY:
            score += 10
        elif chars >= seo_utils.MIN_BODY // 2:
            score += 6
            issues.append('正文 %d 字，建议 ≥%d 字' % (chars, seo_utils.MIN_BODY))
        else:
            issues.append('正文仅 %d 字，内容过薄' % chars)

        # 9) Sitemap 5 分
        if self.seo_sitemap_priority:
            score += 5
        else:
            issues.append('Sitemap 优先级为 0，页面不会被提交')

        # 10) 内链 8 分
        links = data['links_internal']
        if links >= 3:
            score += 8
        elif links:
            score += 4
            issues.append('站内链接仅 %d 条，建议 ≥3 条' % links)
        else:
            issues.append('没有站内链接，爬虫难以沿链发现')

        return min(score, 100), issues

    @api.depends('arch', 'name', 'website_meta_title', 'website_meta_description',
                 'website_meta_keywords', 'seo_primary_keyword', 'seo_keyword_ids',
                 'seo_h1', 'seo_schema_type', 'seo_sitemap_priority', 'website_indexed')
    def _compute_seo_score(self):
        for page in self:
            data = page._cn_analyze() if page.id else {
                'text': '', 'char_count': 0, 'img_total': 0, 'img_alt': 0,
                'links_internal': 0, 'links_external': 0, 'h1': '',
                'h2_count': 0, 'title': '', 'description': '', 'keyword': '',
            }
            score, issues = page._cn_score(data)
            page.seo_score = score
            page.seo_issues = '\n'.join('• %s' % i for i in issues) or '无问题'
            page.seo_stats = '正文 %d 字 · 图片 %d 张（含 alt %d） · 站内链 %d 条' % (
                data['char_count'], data['img_total'], data['img_alt'], data['links_internal'])

    def action_seo_rescan(self):
        self.ensure_one()
        self.seo_last_scan = fields.Datetime.now()
        score, issues = self._cn_score()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': '体检完成：%d 分' % score,
                'message': '、'.join(issues[:3]) if issues else '本页没有发现问题',
                'type': 'success' if not issues else 'warning',
                'sticky': False,
            },
        }

    # ------------------------------------------------------------------
    # 前端 JSON-LD
    # ------------------------------------------------------------------
    @api.model
    def _cn_clear_sitemap_cache(self):
        """核心把 /sitemap.xml 的渲染结果缓存在 ir.attachment 里（SITEMAP_CACHE_TIME）。
        SEO 优先级/收录状态一改，缓存必须一起清，否则改动要等缓存过期才生效。
        """
        Attachment = self.env['ir.attachment'].sudo()
        cached = Attachment.search([('url', '=like', '/sitemap-%')])
        if cached:
            cached.unlink()

    def write(self, vals):
        res = super().write(vals)
        if {'seo_sitemap_priority', 'seo_sitemap_changefreq', 'url',
                'website_published', 'website_indexed'} & set(vals):
            self._cn_clear_sitemap_cache()
        return res

    def unlink(self):
        res = super().unlink()
        self._cn_clear_sitemap_cache()
        return res

    @api.model
    def _cn_domain_for_website(self, website):
        """站点页面域：website_id 指向该站，或是全站共享页（website_id 为空）。"""
        return ['|', ('website_id', '=', website.id), ('website_id', '=', False)]

    @api.model
    def _cn_installed_lang_codes(self):
        codes = []
        for item in self.env['res.lang'].get_installed():
            if isinstance(item, str):
                code = item
            elif isinstance(item, (list, tuple)):
                code = item[0] if item else ''
            else:
                code = getattr(item, 'code', '') or ''
            if code:
                codes.append(code)
        return codes

    @api.model
    def _cn_find_current_page(self, website):
        from odoo.http import request
        if not request or not website:
            return self.browse()
        path = (request.httprequest.path or '/').rstrip('/') or '/'
        candidates = [path]
        for code in self._cn_installed_lang_codes():
            for pfx in ('/%s/' % code, '/%s' % code, '/%s' % code.replace('_', '-')):
                if path.startswith(pfx):
                    rest = '/' + path[len(pfx):].lstrip('/')
                    candidates.append(rest.rstrip('/') or '/')
        pages = self.sudo().search(self._cn_domain_for_website(website) + [
            ('view_id', '!=', False),
            ('website_published', '=', True),
        ])
        for page in pages:
            url = (page.url or '').rstrip('/') or '/'
            if url in candidates:
                return page
        return self.browse()

    def _cn_jsonld_nodes(self, website):
        """面包屑 + 页面节点。"""
        self.ensure_one()
        base = website.get_base_url()
        nodes = []
        chain = []
        node = self
        guard = 0
        while node and guard < 6:
            chain.append(node)
            node = node.parent_id
            guard += 1
        if len(chain) > 1:
            nodes.append({
                '@type': 'BreadcrumbList',
                'itemListElement': [
                    {
                        '@type': 'ListItem',
                        'position': idx + 1,
                        'name': p.website_meta_title or p.name or p.url,
                        'item': base + ('/' + (p.url or '').lstrip('/') if p.url != '/' else '/'),
                    }
                    for idx, p in enumerate(reversed(chain))
                ],
            })
        page_type = self.seo_schema_type if self.seo_schema_type and self.seo_schema_type != 'none' else 'WebPage'
        url = base + ('/' + (self.url or '').lstrip('/') if self.url != '/' else '/')
        item = {
            '@type': page_type,
            '@id': url + '#webpage',
            'url': url,
            'name': self.website_meta_title or self.name or url,
            'inLanguage': website.default_lang_id.code or 'zh_CN',
        }
        if self.website_meta_description:
            item['description'] = self.website_meta_description
        analysis = seo_utils.analyze(self.arch or '')
        if self.seo_h1 or analysis['h1']:
            item['headline'] = self.seo_h1 or analysis['h1']
        if self.seo_target_question:
            item['mainEntity'] = {
                '@type': 'Question',
                'name': self.seo_target_question.strip(),
                'acceptedAnswer': {
                    '@type': 'Answer',
                    'text': (self.seo_summary or self.website_meta_description or '').strip()
                    or (self.website_meta_title or self.name or ''),
                },
            }
            if page_type == 'WebPage':
                item['@type'] = 'FAQPage'
        if self.seo_last_scan:
            item['dateModified'] = self.seo_last_scan.date().isoformat()
        nodes.append(item)
        return nodes

