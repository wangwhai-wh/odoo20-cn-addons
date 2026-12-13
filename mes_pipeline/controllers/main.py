# -*- coding: utf-8 -*-
import base64

from odoo import http, _
from odoo.exceptions import AccessError
from odoo.http import request


class MesGuideController(http.Controller):
    """工艺指南 PDF 受控下载：只有本岗位人员（或技术部/主管）能打开对应工序的指南。"""

    def _can_view(self, guide, user):
        if user.has_group('mes_pipeline.group_mes_tech') or user.has_group('mes_pipeline.group_mes_manager'):
            return True
        return bool(guide.workstation_ids.filtered(lambda w: user in w.user_ids))

    @http.route('/mes/guide/<int:guide_id>', auth='user', type='http', methods=['GET'])
    def download_guide(self, guide_id, **kwargs):
        guide = request.env['mes.process.guide'].sudo().browse(guide_id).exists()
        if not guide or not guide.pdf_file:
            raise AccessError(_('工艺指南不存在或还没有上传 PDF。'))
        if not self._can_view(guide, request.env.user):
            raise AccessError(_('您所在的岗位没有这份工艺指南的查看权限。'))
        pdf = guide.pdf_file
        if hasattr(pdf, 'content'):
            pdf = pdf.content
        elif isinstance(pdf, str):
            pdf = base64.b64decode(pdf)
        filename = (guide.pdf_filename or ('%s-%s.pdf' % (guide.process_id.code or 'GUIDE', guide.version or ''))).replace('"', '')
        return request.make_response(pdf, headers=[
            ('Content-Type', 'application/pdf'),
            ('Content-Disposition', 'inline; filename="%s"' % filename),
        ])
