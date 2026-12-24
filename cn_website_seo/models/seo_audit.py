# -*- coding: utf-8 -*-
from odoo import api, fields, models

from .seo_keyword import _default_website


class CnSeoAudit(models.Model):
    _name = 'cn.seo.audit'
    _description = 'SEO 全站体检批次'
    _order = 'date desc, id desc'

    name = fields.Char(
        '体检批次', required=True,
        default=lambda self: '全站 SEO 体检 %s' % fields.Date.to_string(fields.Date.context_today(self)),
    )
    website_id = fields.Many2one(
        'website', '网站', required=True, index=True,
        default=lambda self: _default_website(self.env),
    )
    date = fields.Datetime('体检时间', default=fields.Datetime.now)
    state = fields.Selection([('draft', '草稿'), ('done', '已完成')], default='draft', required=True)
    line_ids = fields.One2many('cn.seo.audit.line', 'audit_id', '明细')
    page_count = fields.Integer('体检页数', compute='_compute_totals')
    avg_score = fields.Float('平均分', compute='_compute_totals', digits=(5, 1))
    pass_count = fields.Integer('及格页数（≥80）', compute='_compute_totals')
    fail_count = fields.Integer('待整改页数', compute='_compute_totals')
    keyword_count = fields.Integer('关键词数', compute='_compute_totals')
    note = fields.Text('结论')

    @api.depends('line_ids', 'line_ids.score', 'website_id')
    def _compute_totals(self):
        for audit in self:
            lines = audit.line_ids
            audit.page_count = len(lines)
            audit.avg_score = round(sum(lines.mapped('score')) / len(lines), 1) if lines else 0.0
            audit.pass_count = len(lines.filtered(lambda l: l.score >= 80))
            audit.fail_count = len(lines.filtered(lambda l: l.score < 80))
            audit.keyword_count = self.env['cn.seo.keyword'].search_count([
                ('website_id', '=', audit.website_id.id), ('active', '=', True),
            ])

    def action_run_audit(self):
        """跑一遍全站体检：逐页算分、落明细、回写页面最近体检时间。"""
        Line = self.env['cn.seo.audit.line']
        for audit in self:
            audit.line_ids.unlink()
            Page = self.env['website.page'].sudo()
            pages = Page.search(Page._cn_domain_for_website(audit.website_id) + [
                ('view_id', '!=', False),
                ('website_published', '=', True),
            ], order='id')
            # 同一路径存在多条记录时（模板重复页），只体检内容最厚的那一条
            by_url = {}
            for page in pages:
                key = (page.url or '').rstrip('/') or '/'
                best = by_url.get(key)
                if best is None or len(page.arch or '') > len(best.arch or ''):
                    by_url[key] = page
            pages = Page.browse([p.id for p in by_url.values()])
            vals = []
            scores = []
            for page in pages:
                data = page._cn_analyze()
                score, issues = page._cn_score(data)
                scores.append(score)
                vals.append({
                    'audit_id': audit.id,
                    'page_id': page.id,
                    'url': page.url or '/',
                    'title': (page.website_meta_title or page.name or '')[:120],
                    'score': score,
                    'title_len': len(data['title']),
                    'desc_len': len(data['description']),
                    'keyword': data['keyword'][:80],
                    'char_count': data['char_count'],
                    'issues': '\n'.join('• %s' % i for i in issues) or '无问题',
                })
            if vals:
                Line.create(vals)
            pages.write({'seo_last_scan': fields.Datetime.now()})
            audit.write({
                'state': 'done',
                'date': fields.Datetime.now(),
                'note': '共 %d 页，平均 %.1f 分，%d 页需整改' % (
                    len(vals),
                    round(sum(scores) / len(scores), 1) if scores else 0.0,
                    len([s for s in scores if s < 80]),
                ),
            })
        return True

    def action_view_worst(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': '待整改页面（评分升序）',
            'res_model': 'cn.seo.audit.line',
            'view_mode': 'list',
            'domain': [('audit_id', '=', self.id)],
            'context': {'search_default_low_score': 1},
        }

    @api.model
    def _cn_cron_run(self):
        """定时任务入口：每个启用网站跑一次体检。"""
        for website in self.env['website'].search([]):
            audit = self.create({'website_id': website.id})
            audit.action_run_audit()
        return True


class CnSeoAuditLine(models.Model):
    _name = 'cn.seo.audit.line'
    _description = 'SEO 体检明细'
    _order = 'score asc, id'

    audit_id = fields.Many2one('cn.seo.audit', '体检批次', required=True, ondelete='cascade', index=True)
    page_id = fields.Many2one('website.page', '页面', ondelete='cascade')
    url = fields.Char('页面路径')
    title = fields.Char('页面标题')
    keyword = fields.Char('主关键词')
    score = fields.Integer('评分')
    title_len = fields.Integer('标题字数')
    desc_len = fields.Integer('描述字数')
    char_count = fields.Integer('正文字数')
    issues = fields.Text('问题清单')
    page_last_scan = fields.Datetime('页面最近体检', related='page_id.seo_last_scan')

    def action_open_page(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'website.page',
            'res_id': self.page_id.id,
            'view_mode': 'form',
            'target': 'current',
        }
