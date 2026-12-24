# -*- coding: utf-8 -*-
import logging

from odoo import fields, models

_logger = logging.getLogger(__name__)

DEFAULT_AI_ALLOW = ('OAI-SearchBot, ChatGPT-User, PerplexityBot, Claude-SearchBot, '
                    'Claude-User, Googlebot, Bingbot, Baiduspider')
DEFAULT_AI_BLOCK = ('GPTBot, CCBot, Google-Extended, Bytespider, anthropic-ai, '
                    'meta-externalagent, Applebot-Extended')


class Website(models.Model):
    _inherit = 'website'

    # ---- 站点级结构化数据 ----
    seo_enable_jsonld = fields.Boolean('输出 JSON-LD 结构化数据', default=True)
    seo_org_name = fields.Char('组织名称', help='留空取网站名称')
    seo_org_phone = fields.Char('联系电话')
    seo_org_email = fields.Char('联系邮箱')
    seo_org_address = fields.Char('地址')
    seo_org_logo_url = fields.Char('Logo 绝对地址')
    seo_org_same_as = fields.Text('品牌主页/社媒链接', help='一行一个：公众号、抖音、百家号、领英等，写进 Organization.sameAs')

    # ---- robots / AI 爬虫策略 ----
    seo_ai_policy = fields.Selection([
        ('selective', '选择性：放检索型 AI，挡训练型 AI'),
        ('allow', '全部放行'),
        ('block', '全部屏蔽 AI 爬虫'),
    ], string='AI 爬虫策略', default='selective', required=True)
    seo_ai_allow_bots = fields.Char('允许的 AI/搜索爬虫', default=DEFAULT_AI_ALLOW,
                                    help='逗号分隔的 User-Agent 名')
    seo_ai_block_bots = fields.Char('屏蔽的 AI 爬虫', default=DEFAULT_AI_BLOCK,
                                    help='逗号分隔的 User-Agent 名')
    seo_extra_robots = fields.Text('追加 robots.txt 规则', help='会拼到 robots.txt 末尾，支持 Disallow: /web/xxx 这类自定义行')

    # ---- llms.txt / 抓取日志 ----
    seo_llms_summary = fields.Text('llms.txt 站点说明', help='一两句话说明本站做什么、服务谁，生成式引擎会先读这段')
    seo_track_bots = fields.Boolean('记录爬虫抓取日志', default=True)

    # ------------------------------------------------------------------
    # robots.txt
    # ------------------------------------------------------------------
    def _cn_bot_list(self, raw):
        return [b.strip() for b in (raw or '').replace('\n', ',').split(',') if b.strip()]

    def _cn_ai_robots_block(self):
        """拼出 robots.txt 的 AI 策略段；返回纯文本（模板用 t-out 输出）。"""
        self.ensure_one()
        policy = self.seo_ai_policy or 'selective'
        allow = self._cn_bot_list(self.seo_ai_allow_bots)
        block = self._cn_bot_list(self.seo_ai_block_bots)
        lines = ['', '# ---- cn_website_seo: AI / 生成式引擎爬虫策略（%s）----' % policy]
        if policy == 'allow':
            for bot in allow + block:
                lines += ['User-agent: %s' % bot, 'Allow: /', '']
        elif policy == 'block':
            for bot in allow + block:
                lines += ['User-agent: %s' % bot, 'Disallow: /', '']
        else:
            for bot in allow:
                lines += ['User-agent: %s' % bot, 'Allow: /', '']
            for bot in block:
                lines += ['User-agent: %s' % bot, 'Disallow: /', '']
        if self.seo_extra_robots:
            lines += ['# ---- 自定义规则 ----', self.seo_extra_robots.strip(), '']
        return '\n'.join(lines)

    # ------------------------------------------------------------------
    # JSON-LD 节点
    # ------------------------------------------------------------------
    def _cn_jsonld_organization(self):
        self.ensure_one()
        base = (self.domain and ('https://' + self.domain)) if self.domain else self.get_base_url()
        node = {
            '@type': 'Organization',
            '@id': base + '/#organization',
            'name': self.seo_org_name or self.name or 'Website',
            'url': base,
        }
        if self.seo_org_logo_url:
            node['logo'] = self.seo_org_logo_url
        if self.seo_org_phone:
            node['telephone'] = self.seo_org_phone
        if self.seo_org_email:
            node['email'] = self.seo_org_email
        if self.seo_org_address:
            node['address'] = {'@type': 'PostalAddress', 'streetAddress': self.seo_org_address}
        same_as = [u.strip() for u in (self.seo_org_same_as or '').splitlines() if u.strip()]
        if same_as:
            node['sameAs'] = same_as
        return node

    def _cn_jsonld_website(self):
        self.ensure_one()
        base = (self.domain and ('https://' + self.domain)) if self.domain else self.get_base_url()
        return {
            '@type': 'WebSite',
            '@id': base + '/#website',
            'url': base,
            'name': self.name,
            'inLanguage': self.default_lang_id.code or 'zh_CN',
            'publisher': {'@id': base + '/#organization'},
        }

    # ------------------------------------------------------------------
    # 接进 Odoo 20 原生结构化数据框架（_render_jsonld / _get_jsonld_dict）
    # ------------------------------------------------------------------
    def _prepare_jsonld_vals(self):
        """Organization 节点补上电话/邮箱/地址/sameAs；核心字段原样保留。"""
        if len(self) != 1:
            return {}
        node = super()._prepare_jsonld_vals()
        if self.seo_org_name:
            node['name'] = self.seo_org_name
        if self.seo_org_logo_url:
            node['logo'] = self.seo_org_logo_url
        if self.seo_org_phone:
            node['telephone'] = self.seo_org_phone
        if self.seo_org_email:
            node['email'] = self.seo_org_email
        if self.seo_org_address:
            node['address'] = {'@type': 'PostalAddress', 'streetAddress': self.seo_org_address}
        same_as = [u.strip() for u in (self.seo_org_same_as or '').splitlines() if u.strip()]
        if same_as:
            node['sameAs'] = same_as
        return node

    def _get_jsonld_dict(self, is_detail_page=False):
        nodes = list(super()._get_jsonld_dict(is_detail_page=is_detail_page))
        if not self.seo_enable_jsonld:
            return nodes
        try:
            nodes.append(self._cn_jsonld_website())
            page = self.env['website.page'].sudo()._cn_find_current_page(self)
            if page:
                nodes.extend(page._cn_jsonld_nodes(self))
        except Exception:
            _logger.warning('cn_website_seo: 结构化数据生成失败', exc_info=True)
        return nodes

    # ------------------------------------------------------------------
    # llms.txt
    # ------------------------------------------------------------------
    def _cn_llms_txt(self):
        """按已发布页面生成 llms.txt：给 GPTBot / ClaudeBot 这类引擎读的站点地图。"""
        self.ensure_one()
        base = self.get_base_url()
        pages = self.env['website.page'].sudo().search(
            self.env['website.page']._cn_domain_for_website(self) + [
                ('view_id', '!=', False),
                ('website_published', '=', True),
                ('website_indexed', '=', True),
            ], order='seo_sitemap_priority desc, id')
        lines = ['# %s' % (self.seo_org_name or self.name or 'Website')]
        if self.seo_llms_summary:
            lines += ['', '> ' + ' '.join(self.seo_llms_summary.split())]
        lines += ['', '## 主要页面', '']
        qa = []
        seen_urls = set()
        for page in pages:
            url = base + ('/' + (page.url or '').lstrip('/') if page.url != '/' else '/')
            if url in seen_urls:  # 同路径的重复页面只留优先级最高的那条
                continue
            seen_urls.add(url)
            title = (page.website_meta_title or page.name or page.url or '').strip()
            desc = ' '.join((page.website_meta_description or page.seo_summary or '').split())
            lines.append('- [%s](%s)%s' % (title, url, '：' + desc if desc else ''))
            if page.seo_target_question:
                qa.append((page.seo_target_question.strip(), url,
                           ' '.join((page.seo_summary or page.website_meta_description or '').split())))
        if qa:
            lines += ['', '## 常见问答', '']
            for question, url, answer in qa:
                lines.append('- 问：%s → %s%s' % (question, url, '（答：%s）' % answer if answer else ''))
        keywords = self.env['cn.seo.keyword'].sudo().search([('website_id', '=', self.id), ('active', '=', True)])
        if keywords:
            lines += ['', '## 关键词', '']
            lines.append('、'.join(keywords.mapped('name')))
        return '\n'.join(lines) + '\n'

    def action_generate_llms_txt(self):
        for website in self:
            website.llms_txt = website._cn_llms_txt()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'llms.txt 已生成',
                'message': '共 %d 字符，访问 /llms.txt 可直接查看' % len(self[:1].llms_txt or ''),
                'type': 'success',
            },
        }

    def action_run_seo_audit(self):
        self.ensure_one()
        audit = self.env['cn.seo.audit'].create({'website_id': self.id})
        audit.action_run_audit()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'cn.seo.audit',
            'res_id': audit.id,
            'view_mode': 'form',
            'target': 'current',
        }

    # ------------------------------------------------------------------
    # Sitemap 优先级
    # ------------------------------------------------------------------
    def _enumerate_pages(self, query_string=None, force=False, ignore_custom_homepage=False):
        page_map = {}
        Page = self.env['website.page'].sudo()
        for page in Page.search(Page._cn_domain_for_website(self)):
            key = (page.url or '').rstrip('/') or '/'
            prev = page_map.get(key)
            # 同一路径可能有多条 page 记录（模板重复页），取 SEO 优先级高的那条
            if prev is None or (page.seo_sitemap_priority or 0) > (prev.seo_sitemap_priority or 0):
                page_map[key] = page
        for record in super()._enumerate_pages(
                query_string=query_string, force=force,
                ignore_custom_homepage=ignore_custom_homepage):
            loc = (record.get('loc') or '').rstrip('/') or '/'
            page = page_map.get(loc)
            if page:
                if page.seo_sitemap_priority:
                    record['priority'] = round(page.seo_sitemap_priority, 1)
                if page.seo_sitemap_changefreq:
                    record['changefreq'] = page.seo_sitemap_changefreq
            yield record

