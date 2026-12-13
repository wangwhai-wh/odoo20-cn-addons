from odoo import api, fields, models


class Website(models.Model):
    _inherit = "website"

    cn_icp_no = fields.Char("ICP 备案号", help="例如：皖ICP备2026000123号-1，将显示在网站页脚")
    cn_icp_url = fields.Char(
        "ICP 查询链接",
        default="https://beian.miit.gov.cn",
        help="点击备案号跳转的地址，默认工信部备案查询入口",
    )
    cn_police_no = fields.Char("公安备案号", help="例如：皖公网安备 34020202000123号")
    cn_police_url = fields.Char(
        "公安备案查询链接",
        default="https://beian.mps.gov.cn/#/query/webSearch",
    )
    cn_filing_record_id = fields.Many2one(
        "filing.record",
        "关联备案记录",
        domain=[("category_id.code", "=", "WEB_ICP")],
        help="选择备案台账中的网站/域名备案记录，未手填备案号时自动取该记录的外部备案号",
    )
    cn_icp_text = fields.Char("页脚显示备案号", compute="_compute_cn_icp_text")

    @api.depends("cn_icp_no", "cn_filing_record_id", "cn_filing_record_id.external_no")
    def _compute_cn_icp_text(self):
        for website in self:
            website.cn_icp_text = website.cn_icp_no or (
                website.cn_filing_record_id.external_no or ""
            )