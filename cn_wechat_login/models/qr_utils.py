# -*- coding: utf-8 -*-
"""二维码生成：用 reportlab 自带的 QR 编码器画 PNG，不引入额外依赖。"""
import io
import logging

from reportlab.graphics import renderPM
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing

_logger = logging.getLogger(__name__)


def make_qr_png(payload, dpi=360):
    """把任意字符串画成二维码 PNG 字节流。"""
    if not payload:
        raise ValueError('二维码内容为空')
    widget = QrCodeWidget(payload, barLevel='M')
    bounds = widget.getBounds()
    drawing = Drawing(
        bounds[2] - bounds[0],
        bounds[3] - bounds[1],
        transform=[1, 0, 0, 1, -bounds[0], -bounds[1]],
    )
    drawing.add(widget)
    buf = io.BytesIO()
    renderPM.drawToFile(drawing, buf, fmt='PNG', dpi=dpi)
    return buf.getvalue()


def make_qr_data_uri(payload, dpi=360):
    """给模板用的 data URI（少量场景需要内联）。"""
    import base64

    return 'data:image/png;base64,' + base64.b64encode(make_qr_png(payload, dpi)).decode()
