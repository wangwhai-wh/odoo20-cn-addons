# -*- coding: utf-8 -*-
import logging
import time

from odoo import models
from odoo.http import request

_logger = logging.getLogger(__name__)


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _cn_log_crawl(cls, response, started, isolate=False):
        """写一条爬虫抓取日志；任何失败都不允许影响正常请求。

        isolate=True 用于异常分支（4xx/5xx）：那里主事务马上会被回滚，
        所以必须用独立 cursor 立即提交，否则日志跟着业务一起消失。
        """
        try:
            env = getattr(request, 'env', None)
            if env is None or env.cr is None:
                return
            log_model = env['cn.seo.crawl.log'].sudo()
            if isolate:
                log_model._cn_log_request(response, started, isolate=True)
            else:
                with env.cr.savepoint():
                    log_model._cn_log_request(response, started)
        except Exception:
            _logger.debug('cn_website_seo: 爬虫日志写入失败（忽略）', exc_info=True)

    @classmethod
    def _dispatch(cls, endpoint):
        """Odoo 20：_dispatch 是 classmethod(cls, endpoint)，有 controller 的请求走这里。"""
        started = time.monotonic()
        response = super()._dispatch(endpoint)
        cls._cn_log_crawl(response, started)
        return response

    @classmethod
    def _serve_fallback(cls):
        """网站页面（website.page）没有 controller，走的是 fallback 分支，
        不经过 _dispatch，所以必须在这里再挂一次，否则首页、联系页这类
        爬虫最常抓的页面一条日志都留不下来。
        """
        started = time.monotonic()
        response = super()._serve_fallback()
        if response is not None:
            cls._cn_log_crawl(response, started)
        return response

    @classmethod
    def _handle_error(cls, exception):
        """爬虫抓到死链（404/410/5xx）同样是重要信号，单独补一条。"""
        started = time.monotonic()
        response = super()._handle_error(exception)
        try:
            code = int(getattr(exception, 'code', None) or getattr(response, 'status_code', 0) or 0)
            if 400 <= code < 600 and response is not None:
                cls._cn_log_crawl(response, started, isolate=True)
        except Exception:
            _logger.debug('cn_website_seo: 错误分支爬虫日志失败（忽略）', exc_info=True)
        return response
