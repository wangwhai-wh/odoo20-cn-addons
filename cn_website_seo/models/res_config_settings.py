# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # 站点级 SEO
    seo_enable_jsonld = fields.Boolean(related='website_id.seo_enable_jsonld', readonly=False)
    seo_org_name = fields.Char(related='website_id.seo_org_name', readonly=False)
    seo_org_phone = fields.Char(related='website_id.seo_org_phone', readonly=False)
    seo_org_email = fields.Char(related='website_id.seo_org_email', readonly=False)
    seo_org_address = fields.Char(related='website_id.seo_org_address', readonly=False)
    seo_org_logo_url = fields.Char(related='website_id.seo_org_logo_url', readonly=False)
    seo_org_same_as = fields.Text(related='website_id.seo_org_same_as', readonly=False)

    # 爬虫策略
    seo_ai_policy = fields.Selection(related='website_id.seo_ai_policy', readonly=False)
    seo_ai_allow_bots = fields.Char(related='website_id.seo_ai_allow_bots', readonly=False)
    seo_ai_block_bots = fields.Char(related='website_id.seo_ai_block_bots', readonly=False)
    seo_extra_robots = fields.Text(related='website_id.seo_extra_robots', readonly=False)
    seo_track_bots = fields.Boolean(related='website_id.seo_track_bots', readonly=False)

    # llms.txt
    seo_llms_summary = fields.Text(related='website_id.seo_llms_summary', readonly=False)

    def action_seo_generate_llms(self):
        self.website_id.action_generate_llms_txt()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'llms.txt 已生成',
                'message': '共 %d 字符，前台访问 /llms.txt 可见' % len(self.website_id.llms_txt or ''),
                'type': 'success',
            },
        }

    def action_seo_run_audit(self):
        return self.website_id.action_run_seo_audit()
