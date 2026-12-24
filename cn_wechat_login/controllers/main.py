# -*- coding: utf-8 -*-
import logging
from datetime import timedelta

from odoo import fields, http
from odoo.exceptions import AccessDenied, UserError
from odoo.http import request
from odoo.http.session import authenticate as http_authenticate

from ..models.qr_utils import make_qr_png
from ..models.wechat_api import WechatClient

_logger = logging.getLogger(__name__)

CHANNELS = ('wechat', 'wecom')
CHANNEL_LABEL = {'wechat': '微信', 'wecom': '企业微信'}
RATE_WINDOW = 60          # 秒
RATE_MAX = 12             # 同一 IP 每分钟最多建 12 个会话


class CnWechatLoginController(http.Controller):

    # ------------------------------------------------------------------ 工具
    def _sess(self):
        return request.env['cn.wechat.login.session'].sudo()

    def _json(self, payload, status=200):
        return request.make_json_response(payload, status=status)

    def _ip(self):
        return request.httprequest.remote_addr or ''

    def _ua(self):
        return request.httprequest.user_agent.string or ''

    def _rate_limited(self):
        since = fields.Datetime.now() - timedelta(seconds=RATE_WINDOW)
        count = self._sess().search_count([('ip', '=', self._ip()), ('create_date', '>=', since)])
        return count >= RATE_MAX

    def _render_error(self, message, status=400):
        return request.render('cn_wechat_login.oauth_result', {
            'ok': False, 'message': message,
        }, status=status)

    def _safe_next(self, next_url):
        """只允许站内相对路径，避免 open redirect。"""
        if not next_url or not isinstance(next_url, str):
            return ''
        if not next_url.startswith('/') or next_url.startswith('//'):
            return ''
        if '\\' in next_url or 'http' in next_url.lower():
            return ''
        return next_url

    # ------------------------------------------------------- 建会话（拿二维码）
    @http.route('/cn_wechat/session', type='http', auth='public', methods=['POST'], csrf=True)
    def create_session(self, channel='wecom', **kw):
        if channel not in CHANNELS:
            return self._json({'ok': False, 'message': '不支持的登录渠道'}, status=400)
        cfg = self._sess()._cfg()
        enabled = cfg['wx_enabled'] if channel == 'wechat' else cfg['wecom_enabled']
        if not enabled:
            return self._json({'ok': False, 'message': '%s扫码登录未启用' % CHANNEL_LABEL[channel]},
                              status=400)
        if self._rate_limited():
            return self._json({'ok': False, 'message': '请求过于频繁，请稍后再试'}, status=429)
        try:
            sess = self._sess().create_session(channel, ip=self._ip(), user_agent=self._ua())
        except UserError as exc:
            return self._json({'ok': False, 'message': str(exc)}, status=400)
        return self._json({
            'ok': True,
            'token': sess.token,
            'channel': channel,
            'demo': sess.demo,
            'ttl': int((sess.expires_at - fields.Datetime.now()).total_seconds()),
            'qr': '/cn_wechat/qr/%s.png' % sess.token,
            'mobile': ('/cn_wechat/mobile/%s' % sess.token) if sess.demo else '',
        })

    # ------------------------------------------------------------------ 二维码
    @http.route('/cn_wechat/qr/<string:token>.png', type='http', auth='public', methods=['GET'],
                csrf=False)
    def qr_png(self, token, **kw):
        sess = self._sess().search([('token', '=', token)], limit=1)
        if not sess or not sess.qr_payload:
            return request.not_found()
        try:
            png = make_qr_png(sess.qr_payload)
        except Exception as exc:  # noqa: BLE001
            _logger.exception('二维码生成失败：%s', exc)
            return request.not_found()
        return request.make_response(png, headers=[
            ('Content-Type', 'image/png'),
            ('Cache-Control', 'no-store, max-age=0'),
        ])

    # ------------------------------------------------------------ 轮询登录状态
    @http.route('/cn_wechat/status/<string:token>', type='http', auth='public', methods=['GET'],
                csrf=False)
    def status(self, token, **kw):
        sess = self._sess().search([('token', '=', token)], limit=1)
        if not sess:
            return self._json({'state': 'unknown', 'message': '二维码不存在'})
        if sess.state in ('pending', 'scanned') and sess._is_expired():
            sess.write({'state': 'expired'})
        if sess.state == 'confirmed' and sess.purpose == 'bind':
            # 绑定已在手机端落库，前端只需提示结果
            return self._json({'state': 'bound', 'redirect': '/odoo',
                               'nickname': sess.nickname or ''})
        if sess.state == 'confirmed' and sess.purpose == 'login':
            user = sess.user_id
            if not user:
                return self._json({'state': 'error', 'message': '会话没有关联账号'})
            if request.session.uid == user.id:
                # 本浏览器已经是这个账号：直接作废令牌
                sess.write({'state': 'used', 'used_at': fields.Datetime.now()})
                return self._json({'state': 'ok', 'redirect': '/odoo'})
            if request.session.uid:
                # 浏览器已登录别的账号：扫码登录不做静默换人，必须由人显式退出后再登
                current = request.env.user
                sess.write({'state': 'cancelled'})
                _logger.info('扫码登录被拒：当前会话 uid=%s，扫码身份 uid=%s', current.id, user.id)
                return self._json({
                    'state': 'conflict',
                    'message': '当前浏览器已登录「%s」，而扫码身份是「%s」。'
                               '为避免误切账号，请先退出当前账号再扫码登录；'
                               '如果只是想把该%s绑到当前账号，请到「我的账户 → 微信/企业微信」发起绑定。'
                               % (current.name, user.name, CHANNEL_LABEL[sess.channel]),
                    'logout': '/web/session/logout',
                })
            credential = {
                'type': 'wechat',
                'login': user.login,
                'wx_token': sess.token,
                'channel': sess.channel,
            }
            try:
                http_authenticate(request.session, request.env, credential)
            except AccessDenied:
                return self._json({'state': 'error',
                                   'message': '该账号不允许扫码登录，请联系管理员'})
            except Exception as exc:  # noqa: BLE001
                _logger.exception('微信扫码登录建立会话失败：%s', exc)
                return self._json({'state': 'error', 'message': '登录失败，请重试'})
            return self._json({'state': 'ok', 'redirect': '/odoo'})
        return self._json({
            'state': sess.state,
            'channel': sess.channel,
            'nickname': sess.nickname or '',
        })

    # ------------------------------------------------------------ OAuth 回调
    @http.route('/cn_wechat/oauth/<string:channel>', type='http', auth='public', methods=['GET'],
                csrf=False)
    def oauth_callback(self, channel, code=None, state=None, **kw):
        if channel not in CHANNELS:
            return self._render_error('未知的登录渠道')
        if not code or not state:
            return self._render_error('缺少 code / state，授权未完成或已被取消。')
        sess = self._sess().search([('token', '=', state), ('channel', '=', channel)], limit=1)
        if not sess:
            return self._render_error('二维码已失效，请回到登录页刷新后重新扫码。')
        if sess.state not in ('pending', 'scanned'):
            return self._render_error('该二维码已被使用，请重新扫码。')
        if sess._is_expired():
            sess.write({'state': 'expired'})
            return self._render_error('二维码已过期，请重新扫码。')
        try:
            profile = WechatClient(request.env).profile(channel, code)
        except UserError as exc:
            sess.action_scan()
            return self._render_error(str(exc))
        identity = profile.get('openid') if channel == 'wechat' else profile.get('userid')
        sess.write({'nickname': profile.get('nickname') or False})
        if not sess.action_scan(identity, profile.get('nickname')):
            return self._render_error('扫码状态已失效，请重新扫码。')

        if sess.purpose == 'bind':
            target = sess.bind_user_id
            if not target:
                return self._render_error('绑定会话没有目标账号，请重新发起绑定。')
            try:
                sess.with_context(unionid=profile.get('unionid')).action_confirm(target)
            except UserError as exc:
                return self._render_error(str(exc))
            return request.render('cn_wechat_login.oauth_result', {
                'ok': True,
                'message': '%s已绑定到账号「%s」，可以回到电脑使用扫码登录。'
                           % (CHANNEL_LABEL[channel], target.name),
            })

        user, reason = self._find_user(channel, profile)
        if not user:
            return self._render_error(
                reason or ('这个%s还没有绑定任何 Odoo 账号。请先用账号密码登录，在「我的账户 → 微信/企业微信」里完成绑定。'
                           % CHANNEL_LABEL[channel]))
        try:
            sess.with_context(unionid=profile.get('unionid')).action_confirm(user)
        except UserError as exc:
            return self._render_error(str(exc))
        return request.render('cn_wechat_login.oauth_result', {
            'ok': True,
            'message': '登录已确认，请回到电脑浏览器，页面会自动进入系统。',
        })

    def _find_user(self, channel, profile):
        """按扫码身份找账号。返回 (user, 失败原因)。

        微信先用 openid 精确命中；只有当 openid 没命中时才退化到 unionid，
        并且命中多个账号时一律拒绝——否则同一个微信绑了两个账号，
        登录会随机进其中一个，等于进错身份。
        """
        Users = request.env['res.users'].sudo()
        if channel == 'wechat':
            user = Users.search([('wechat_openid', '=', profile['openid'])], limit=1)
            if user:
                return user, ''
            unionid = profile.get('unionid')
            if unionid:
                users = Users.search([('wechat_unionid', '=', unionid)])
                if len(users) > 1:
                    _logger.error('UnionID %s… 命中 %s 个账号 %s，拒绝扫码登录',
                                  unionid[:4], len(users), users.ids)
                    return False, ('该微信在系统里关联了多个 Odoo 账号（%s），'
                                   '为避免登进错误身份已拒绝登录。请管理员在「设置 → 用户」里清理重复绑定。'
                                   % '、'.join(users.mapped('name')))
                if users:
                    return users, ''
            return False, ''
        return Users.search([('wecom_userid', '=', profile['userid'])], limit=1), ''

    # ------------------------------------------------------- 演示：模拟手机页
    @http.route('/cn_wechat/mobile/<string:token>', type='http', auth='public', methods=['GET'],
                csrf=False)
    def mobile_page(self, token, **kw):
        sess = self._sess().search([('token', '=', token)], limit=1)
        if not sess:
            return self._render_error('二维码不存在或已失效。')
        if not sess.demo:
            return self._render_error('当前是正式模式，请直接用手机扫码，不要打开此页。')
        sess._touch_expired()
        users = request.env['res.users'].sudo().browse()
        if sess.purpose == 'login':
            users = request.env['res.users'].sudo().search([
                ('share', '=', False), ('active', '=', True), ('wechat_login_allowed', '=', True),
            ], order='id', limit=30)
        return request.render('cn_wechat_login.mobile_page', {
            'sess': sess,
            'users': users,
            'channel_label': CHANNEL_LABEL[sess.channel],
            'csrf_token': request.csrf_token(),
        })

    @http.route('/cn_wechat/mobile/<string:token>/confirm', type='http', auth='public',
                methods=['POST'], csrf=True)
    def mobile_confirm(self, token, user_id=None, **kw):
        sess = self._sess().search([('token', '=', token)], limit=1)
        if not sess:
            return self._render_error('二维码不存在或已失效。')
        if not sess.demo:
            return self._render_error('当前是正式模式，不能通过模拟页确认。')
        if sess.state not in ('pending', 'scanned'):
            return self._render_error('该二维码已使用或已过期，请回到电脑刷新。')
        user = request.env['res.users'].sudo().browse(int(user_id or 0)).exists()
        if sess.purpose == 'bind':
            user = sess.bind_user_id
        if not user:
            return self._render_error('请选择一个要登录的账号。')
        # 模拟身份：正式环境由微信返回 openid，演示时用固定前缀便于区分
        identity = ('demo-wx-%s' if sess.channel == 'wechat' else 'demo-wecom-%s') % user.id
        sess.action_scan(identity, user.name)
        try:
            sess.with_context(unionid='demo-union-%s' % user.id).action_confirm(user)
        except UserError as exc:
            return self._render_error(str(exc))
        return request.render('cn_wechat_login.mobile_page', {
            'sess': sess,
            'users': request.env['res.users'].sudo().browse(),
            'channel_label': CHANNEL_LABEL[sess.channel],
            'csrf_token': request.csrf_token(),
        })

    # ---------------------------------------------------------- 扫码页 / 绑定页
    @http.route('/cn_wechat/qr', type='http', auth='public', methods=['GET'], csrf=False)
    def qr_page(self, channel='wecom', **kw):
        if channel not in CHANNELS or self._rate_limited():
            return self._render_error('暂时无法生成二维码，请稍后再试。')
        cfg = self._sess()._cfg()
        try:
            sess = self._sess().create_session(channel, ip=self._ip(), user_agent=self._ua())
        except UserError as exc:
            return self._render_error(str(exc))
        return request.render('cn_wechat_login.qr_page', {
            'sess': sess,
            'channel_label': CHANNEL_LABEL[channel],
            'demo': cfg['mode'] == 'demo',
            'ttl': cfg['ttl'],
            'next_url': '',
        })

    @http.route('/cn_wechat/bind/<string:channel>', type='http', auth='user', methods=['GET'],
                csrf=False)
    def bind_start(self, channel, next=None, u=None, **kw):
        if channel not in CHANNELS:
            return self._render_error('不支持的绑定渠道。')
        next_url = self._safe_next(next)
        # 绑定目标默认是当前登录人；管理员在用户表单里代绑时才允许指定他人。
        # 只认登录会话，不认 URL 里的身份，避免有人构造参数把微信身份写到别人账号上。
        target = request.env.user
        try:
            target_id = int(u or 0)
        except (TypeError, ValueError):
            target_id = 0
        if target_id and target_id != request.env.user.id:
            if not request.env.user.has_group('base.group_system'):
                return self._render_error('只能绑定到当前登录账号；如需为他人绑定，请由管理员操作。', 403)
            target = request.env['res.users'].sudo().browse(target_id).exists()
            if not target:
                return self._render_error('目标账号不存在或已归档。', 404)
        label = CHANNEL_LABEL[channel]
        already = target.wechat_openid if channel == 'wechat' else target.wecom_userid
        if already:
            return self._render_error(
                '账号「%s」已经绑定%s，不能直接叠加新的身份。请回到用户资料，'
                '先点「解除绑定」，再重新发起扫码绑定。' % (target.name, label), 409)
        sess = self._sess().create_session(channel, purpose='bind', bind_user=target,
                                           ip=self._ip(), user_agent=self._ua())
        # 正式模式 qr_payload 就是微信授权链接，直接跳过去；演示模式回本页显示二维码
        if not sess.demo:
            return request.redirect(sess.qr_payload)
        return request.render('cn_wechat_login.qr_page', {
            'sess': sess,
            'channel_label': CHANNEL_LABEL[channel],
            'demo': True,
            'ttl': self._sess()._cfg()['ttl'],
            'next_url': next_url,
        })
