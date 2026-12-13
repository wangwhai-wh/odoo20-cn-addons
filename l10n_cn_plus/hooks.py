# -*- coding: utf-8 -*-
import logging

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """新库安装后如果还没有科目表，自动载入企业会计准则科目表。

    已有科目表（如 generic_coa）的库不动，避免破坏存量数据；
    这类库可以在「中国会计 → 载入中国科目表」里手动切换。
    """
    company = env.company
    if not company:
        return
    if company.chart_template or env['account.account'].search_count([], limit=1):
        _logger.info('l10n_cn_plus: 公司已有科目表(%s)，跳过自动载入', company.chart_template)
        return
    try:
        env['account.chart.template'].try_loading('cn_large_bis', company=company, install_demo=False)
        _logger.info('l10n_cn_plus: 已载入企业会计准则科目表')
    except Exception:  # noqa: BLE001
        _logger.exception('l10n_cn_plus: 自动载入中国科目表失败，请手动载入')
