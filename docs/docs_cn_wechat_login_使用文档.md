# cn_wechat_login 使用文档（Odoo 20）

> 模块：微信 / 企业微信扫码登录与账号绑定 · 版本 `20.0.1.0.0` · 许可 LGPL-3
> 依赖：`base`、`web`（不依赖企业版模块）
> 演示环境：Odoo 20 社区版实库 `odoo20`（http://192.168.10.138:8069，端口 8069）

---

## 1. 模块能做什么

| 能力 | 说明 |
| --- | --- |
| 扫码登录 | 登录页在密码框下方多出「扫码登录」卡片，可切换 **企业微信 / 微信** 两个渠道；手机扫码确认后浏览器自动登录，无需输入密码 |
| 账号绑定 | 一个 Odoo 账号可绑定微信 OpenID / UnionID、企业微信 UserID；**同一身份只能绑一个账号**，重复绑定会被拒绝并提示已占用账号 |
| 自助解绑 | 用户表单「微信 / 企业微信」页签可看绑定状态、绑定时间，管理员或本人可一键解绑 |
| 账号级开关 | 每个账号有「允许扫码登录」开关，财务、出纳等关键岗位可单独关闭，只保留密码 + 二次验证 |
| 登录方式总闸 | 可关闭「保留账号密码登录」，关闭后只有管理员（`base.group_system`）还能用密码登录，避免全员被锁在门外 |
| 全程留痕 | 绑定、解绑、扫码登录、登录失败、令牌过期都写日志，含渠道、身份（脱敏）、IP、时间、结果 |
| 独立扫码页 | `/cn_wechat/qr?channel=wechat` 可常驻车间大屏或前台平板，扫码即登录 |
| 演示模式 | `mode=demo` 时二维码指向模拟手机页，无需真实微信即可在内网跑通全链路（正式上线再切 OAuth） |

---

## 2. 安装与升级

模块源码目录：`odoo20-cn-addons/cn_wechat_login/`，放到 Odoo 的 addons 路径下即可安装。

```bash
# 上传到 addons 目录
sudo rsync -a cn_wechat_login/ /opt/odoo20/addons/odoo20-cn-addons/cn_wechat_login/
sudo chown -R odoo:odoo /opt/odoo20/addons/odoo20-cn-addons/cn_wechat_login

# 安装（首次）
sudo -u odoo /opt/odoo20/venv/bin/python /opt/odoo20/server/odoo-bin \
  -c /opt/odoo20/config/odoo.conf -d odoo20 -i cn_wechat_login --stop-after-init
sudo systemctl restart odoo20

# 升级（改代码后）
sudo -u odoo /opt/odoo20/venv/bin/python /opt/odoo20/server/odoo-bin \
  -c /opt/odoo20/config/odoo.conf -d odoo20 -u cn_wechat_login --stop-after-init
sudo systemctl restart odoo20
```

安装后如果后台页面空白或样式错乱，清一次前端资源包缓存即可（改过视图后 Odoo 需要重新生成 bundle）：

```bash
sudo -u odoo /opt/odoo20/venv/bin/python /opt/odoo20/server/odoo-bin shell -c /opt/odoo20/config/odoo.conf -d odoo20 <<'PY'
env['ir.attachment'].sudo().search([('url', 'like', '/web/assets/%')]).unlink()
env.cr.commit()
PY
sudo systemctl restart odoo20
```

---

## 3. 配置项（设置 → 微信登录）

| 配置 | 参数键 | 说明 |
| --- | --- | --- |
| 启用微信扫码登录 | `cn_wechat_login.wx_enabled` | 微信开放平台「网站应用」 |
| 启用企业微信扫码登录 | `cn_wechat_login.wecom_enabled` | 企业微信自建应用 |
| 微信 AppID / AppSecret | `wx_appid` / `wx_secret` | 开放平台网站应用凭据 |
| 企业微信 CorpID / AgentId / Secret | `wecom_corp_id` / `wecom_agent_id` / `wecom_secret` | 企业微信管理后台 → 应用管理 |
| 运行模式 | `mode` | `demo` 演示（模拟手机页确认）/ `oauth` 正式（走微信授权） |
| 回调前缀 | `base_url` | 必须与微信后台备案域名一致，如 `https://erp.example.com` |
| 二维码有效期 | `ttl` | 默认 300 秒，过期自动作废 |
| 保留账号密码登录 | `password_login` | 关闭后仅管理员可用密码登录 |

> 密钥类字段只写不读（界面不显示明文已存值），升级或迁移后需重新填写。
> 文档与截图中的凭据均为演示占位值，**上线前必须替换为真实凭据**。

---

## 4. 使用流程

### 4.1 扫码登录（演示模式，内网可跑）

1. 打开 `/web/login`，页面下方出现「扫码登录」卡片，默认企业微信，可切「微信」；
2. 二维码默认 5 分钟有效，过期页面会提示并自动换一张；
3. 演示模式下点「模拟手机页」，选择账号 → 确认；
4. 电脑端 2 秒内轮询到确认，自动建立会话并跳转 `/odoo`；
5. 同一张二维码**只能登录一次**，再次轮询返回 `used`。

### 4.2 扫码登录（正式 OAuth 模式）

1. 微信开放平台创建「网站应用」，拿到 AppID/AppSecret，配置授权回调域（如 `erp.example.com`）；
2. 企业微信管理后台创建自建应用，拿到 CorpID / AgentId / Secret，配置可信域名与「企业微信授权登录」回调；
3. 后台把 `mode` 改为 `oauth`，填全凭据与 `base_url`；
4. 二维码内容变为 `open.weixin.qq.com/connect/qrconnect` / `open.work.weixin.qq.com/wwopen/sso/qrConnect` 授权链接，`state` 为一次性登录令牌；
5. 用户扫码授权后回调 `/cn_wechat/oauth/<channel>`，服务端用 code 换 openid/userid，再按绑定关系登录。

> 若该微信/企业微信尚未绑定任何 Odoo 账号，回调页会提示「该身份未绑定账号，请先登录后在个人资料里绑定」，不会自动建号。

### 4.3 在个人资料里绑定 / 重绑 / 解绑

1. 用账号密码登录，打开自己的用户资料（右上角头像 →「首选项」，或直接访问 `/odoo/users/<自己的 id>`）；
2. 切到「微信 / 企业微信」页签，两个渠道各有一个状态徽章：未绑定显示灰色「未绑定」，已绑定显示绿色「已绑定」；
3. 点「扫码绑定微信」/「扫码绑定企业微信」，跳到绑定页，标题下方写明「绑定到账号：张三」，用手机扫码确认；
4. 确认后页面 2 秒内自动跳回资料页，页签变为「已绑定」，并显示昵称、脱敏 OpenID/UserID（`abcd****wxyz`）、绑定时间；
5. **已绑定时页签只出现「解除绑定」，不会再出现「扫码绑定」**——两个按钮共用同一位置（就在状态徽章正下方），所以状态切换时按钮不会跳动。要换身份必须先解绑：点「解除绑定」→ 弹窗确认「确定解除该账号的微信绑定？解绑后不能再扫码登录。」→ 确定后状态回到「未绑定」，同一位置的按钮换回「扫码绑定」，再扫一次即完成换绑（绑定时间刷新，日志记一次解绑 + 一次绑定）；
6. 管理员在别人的资料页也能点「扫码绑定」，绑定目标是被打开的那个人，不是管理员自己；普通用户手工把 `?u=` 改成别人会得到 403。
7. 已绑定状态下如果直接访问旧绑定链接（或刷新历史页面），后端 `bind_start` 返回 409 并提示「该账号已绑定微信，请先点「解除绑定」」，不会悄悄叠加第二个身份。

### 4.4 后台菜单

`设置 → 技术 → 微信登录`：

- **扫码登录会话**：所有二维码会话（令牌、渠道、状态、用途、登录账号、IP、过期时间），可按状态/渠道筛选；
- **绑定与登录日志**：绑定、解绑、登录、登录失败、令牌过期，身份脱敏显示（前 4 后 4）。

定时任务 `ir_cron_expire_wx_sessions` 每 5 分钟把过期会话置为 `expired`，避免残留。

---

## 5. 安全设计

| 风险 | 处理 |
| --- | --- |
| 冒用他人二维码登录 | 令牌 300 秒过期、一次性消费；`state` 只存服务端，前端拿不到 uid |
| 直接调 `/web/session/authenticate` 伪造扫码 | 认证走 `res.users._check_credentials` 的 `type=wechat` 分支，必须持有未被消费的已确认令牌，否则 `AccessDenied` |
| 同一身份绑多个账号 | 绑定时做唯一性校验（`wechat_openid` / `wecom_userid` 唯一占用） |
| 关键岗位被扫码绕过二次验证 | 账号级「允许扫码登录」开关，关闭后该账号扫码登录直接拒绝并记失败日志 |
| 全员被锁在门外 | 关闭密码登录后仍保留 `base.group_system` 管理员密码通道 |
| 二维码接口被刷 | `/cn_wechat/session` 同 IP 每分钟最多 12 次 |
| 身份泄露在日志里 | 日志只写脱敏身份（前 4 后 4），不写完整 openid |
| 绑定页被陌生人利用 | `/cn_wechat/bind/*` 要求已登录（`auth='user'`），绑定目标默认固定为当前会话用户 |
| 管理员代绑绑错人 | `u=` 指定他人只对 `base.group_system` 生效，普通用户 403；目标不存在返回 404；日志记「由 X 代操作」 |
| 绑定页被当成跳板 | `next` 只接受站内相对路径（`/` 开头、无 `//`、无 `http`），外部地址直接丢弃 |

---

## 6. 实库验证结果（2026-12-24）

### 6.1 扫码登录全链路（13 项，全 PASS）

| # | 断言 | 结果 |
| --- | --- | --- |
| 1 | 登录页 200 | PASS |
| 2 | 登录页含扫码区块 `cn_wx_login` | PASS |
| 3 | 取到 csrf_token | PASS |
| 4 | 建扫码会话返回 token / channel / demo / ttl | PASS |
| 5 | 演示模式返回模拟手机页地址 | PASS |
| 6 | 二维码 PNG 可下载（12281 字节真 PNG） | PASS |
| 7 | 初始状态 `pending` | PASS |
| 8 | 模拟手机页 200 | PASS |
| 9 | 模拟确认 200 | PASS |
| 10 | 轮询返回 `{'state':'ok','redirect':'/odoo'}` | PASS |
| 11 | 会话已登录（uid=2） | PASS |
| 12 | 同一令牌再次轮询返回 `used` | PASS |
| 13 | 令牌一次性（不重复建会话） | PASS |

### 6.2 绑定与开关（10 项，全 PASS）

| # | 断言 | 结果 |
| --- | --- | --- |
| 1 | 管理员已绑定 `demo-wecom-2` | PASS |
| 2 | 同一身份绑第二个账号被拒（提示「已绑定到账号 Administrator」） | PASS |
| 3 | 解绑后 `wecom_userid` 清空 | PASS |
| 4 | 身份释放后可绑到张敏 | PASS |
| 5 | 绑定动作写入日志 | PASS |
| 6 | 同账号重复绑定自己的身份允许 | PASS |
| 7 | 关闭「允许扫码登录」的账号扫码登录被拒 | PASS |
| 8 | `password_login=False` 时普通账号密码登录被拒（AccessDenied） | PASS |
| 9 | `password_login=True` 时密码登录恢复 | PASS |
| 10 | 收尾还原管理员绑定 | PASS |

> 说明：后台列表页、设置页、用户表单页签的界面截图未纳入本次交付——本机内置浏览器内核不支持 ES 模块，Odoo 20 后台 SPA 无法渲染（登录页、扫码页、模拟手机页这类服务端渲染页面不受影响）。后台界面请在本机 Chrome/Edge 打开 <http://192.168.10.138:8069> 查看，菜单与页签位置见第 4 节。

---

## 7. 数据模型与路由

**模型**

- `cn.wechat.login.session`：二维码会话（token、channel、purpose=login/bind、state=pending/scanned/confirmed/used/expired、identity、nickname、ip、user_id、bind_user_id、expire_at）
- `cn.wechat.binding.log`：绑定与登录日志（user_id、channel、action=bind/unbind/login/login_fail/demo_login/expire、identity_masked、ip、note、session_id）
- `res.users` 扩展字段：`wechat_openid`、`wechat_unionid`、`wechat_nickname`、`wechat_bound_at`、`wecom_userid`、`wecom_name`、`wecom_bound_at`、`wechat_login_allowed`、`wechat_bound`、`wecom_bound`

**路由**

| 路由 | 方法 | 权限 | 用途 |
| --- | --- | --- | --- |
| `/cn_wechat/session` | POST | public + csrf | 建扫码会话、拿二维码 |
| `/cn_wechat/status/<token>` | GET | public | 轮询状态，确认后建会话 |
| `/cn_wechat/qr/<token>.png` | GET | public | 二维码 PNG（reportlab 现画） |
| `/cn_wechat/qr?channel=` | GET | public | 独立扫码页（大屏常驻） |
| `/cn_wechat/mobile/<token>` | GET | public | 演示模式模拟手机页 |
| `/cn_wechat/mobile/<token>/confirm` | POST | public + csrf | 模拟手机确认 |
| `/cn_wechat/bind/<channel>` | GET | user | 绑定入口（绑定到当前账号） |
| `/cn_wechat/oauth/<channel>` | GET | public | 微信 / 企业微信授权回调 |

---

## 8. 常见问题

**Q：登录页没有出现扫码卡片？**
检查两个渠道开关是否至少开一个，以及 `ir.config_parameter` 里 `cn_wechat_login.*` 是否写入（odoo shell 里写参数必须 `env.cr.commit()`，否则进程重启后丢失）。

**Q：扫码后一直停在「已扫码，请确认」？**
手机端确认动作没到服务器：演示模式看模拟手机页是否点到了「确认」；OAuth 模式看回调域名是否与 `base_url` 一致、code 是否被重复使用。

**Q：提示「该身份未绑定账号」？**
先密码登录，再用 `/cn_wechat/bind/wecom` 绑定一次；或管理员在用户表单里核对绑定状态。

**Q：改了密钥但扫码报授权失败？**
密钥字段是只写字段，留空保存不会覆盖旧值；确认保存后重启服务，日志里能看到具体错误码。

**Q：企业微信扫码没有反应？**
自建应用需开启「企业微信授权登录」，可信域名必须是备案过的域名，`base_url` 不要带路径。

---

## 9. 缺陷修复记录

### 9.1 第一轮（演示录制时发现）

| # | 现象 | 根因 | 修复 |
| --- | --- | --- | --- |
| 1 | 绑定页标题写成「企业微信扫码登录」 | 标题硬编码「扫码登录」 | 按 `sess.purpose` 区分：绑定用途显示「企业微信扫码绑定」，副标题改为「绑定到当前登录账号，二维码有效期 300 秒」 |
| 2 | 绑定页手机确认后页面无任何反馈 | `/cn_wechat/status` 只认 `purpose=login`，绑定会话查不到；前端也没有 `bound` 分支 | 状态接口支持绑定用途，返回 `{'state':'bound'}`；前端提示「绑定完成，可以关闭此页面了」 |

### 9.2 第二轮（按真实使用顺序复查后修正）

按「先登录 → 再绑定 → 退出 → 用扫码登录」的正确顺序复查，发现第一轮有 3 处判断错误或漏测：

| # | 问题 | 性质 | 现行行为 |
| --- | --- | --- | --- |
| 3 | 已登录 A 时扫 B 的码会静默换成 B（第一轮曾被当成「换人 bug」修好） | **方向错误**：扫码登录不该暗地里换账号，那等于给「诱导管理员扫我的码」留了口子 | 已登录且扫码身份不是本人时，接口返回 `state=conflict` 并作废令牌，会话身份**保持不变**；页面提示「请先退出当前账号再扫码登录；只想绑定请走绑定入口」，并给出带 CSRF 的「退出当前账号」按钮 |
| 4 | 同一微信换 appid 后（OpenID 变、UnionID 不变）可以绑到第二个 Odoo 账号 | **真漏洞**：一个自然人占两个账号，登录侧按 UnionID 回退匹配会命中多个账号，等于登进错误身份 | 绑定同时校验 `wechat_openid` 与 `wechat_unionid`（企业微信校验 `wecom_userid`），任一已属他人即拒绝，并直接点名「已绑定到账号 X」 |
| 5 | 登录侧 `_find_user` 用 `search(limit=1)` 兜 UnionID，命中多个时随机取一个 | **真隐患** | UnionID 命中多于 1 个账号时**拒绝登录**，报错里列出冲突账号，要求管理员清理 |
| 6 | 「退出登录」用了 `<a href="/web/session/logout">` | **真缺陷**：Odoo 20 该路由只接受 `POST` + CSRF，GET 链接点了不生效（实测退出后 uid 仍为 30） | 登录页与扫码页各预置一个含 CSRF 的隐藏 POST 表单，提示里的「退出登录」改为提交该表单 |
| 7 | 换绑自己的新微信时，日志只记新身份 | 追溯不到覆盖 | 绑定日志 note 追加「覆盖原绑定 xxxx…」（旧身份脱敏） |

### 9.3 回归结果（实库 http://192.168.10.138:8069）

| 用例集 | 覆盖 | 结果 |
| --- | --- | --- |
| `bind_probe.py` | 他人 OpenID / 同 UnionID 换 appid / 他人企业微信 UserID 均拒绝；自绑幂等；换绑自己允许；同 UnionID 多账号可检出 | 8 项全 PASS |
| `wx_order_test.py` | 未登录扫码进 30 → 已登录扫 29 返回 conflict 且仍是 30 → 登录态绑定企业微信返回 bound → POST 退出后 uid 为空 → 再扫码进 30 | 13 项全 PASS |
| `wx_page_check.py` | 已登录时登录页/扫码页提示「扫码不会切换账号」且带 CSRF 退出表单 | 6 项全 PASS |
| `wx_flow_test.py` / `wx_bind_test.py` / `wx_rules_test.py` | 原有登录、绑定、开关、限流回归 | 33 项全 PASS |

> Odoo 20 两个坑：`authenticate` / `logout` 已从 `Session` 方法改成 `odoo.http.session` 下的模块级函数（`request.session.logout()` 会报 `'Session' object has no attribute 'logout'`）；`/web/session/logout` 只接受 POST + CSRF，GET 不会真的退出。

### 9.4 第三轮（绑定入口收进个人资料）

原来绑定只有裸链接 `/cn_wechat/bind/xxx`，绑完停在「可以关闭此页面了」，资料页里也看不出绑没绑。这一轮把它做成资料页里的标准操作：

| # | 改动 | 说明 |
| --- | --- | --- |
| 8 | 用户表单「微信 / 企业微信」页签 | 每个渠道一行状态徽章（已绑定绿 / 未绑定灰）、昵称、**脱敏** OpenID/UserID、绑定时间；按钮按状态**互斥**切换：未绑定只出「扫码绑定」，已绑定只出「解除绑定」 |
| 9 | 页签内按钮直接发起绑定 | `action_open_bind_wechat` / `_wecom` 返回 `ir.actions.act_url`，URL 带 `next=`（绑完回资料页）和 `u=`（绑定目标） |
| 10 | 绑定成功自动回资料页 | `bind_start` 接收 `next`，仅接受站内相对路径（白名单校验，外部地址丢弃）；前端轮询到 `bound` 后 2 秒内 `location.href = next` |
| 11 | 绑定目标以表单记录为准 | 原实现固定绑 `request.env.user`，管理员在张敏资料页点「扫码绑定」会把微信绑到管理员自己（实测复现）。改为读 `u`：等于当前用户才允许；不等于当前用户时仅 `base.group_system` 可代绑，否则 403 |
| 12 | 代绑留痕 | 绑定日志 note 追加「由 X 代操作」，与「覆盖原绑定」并存 |
| 13 | 关闭扫码登录后禁止发起绑定 | 账号勾掉「允许扫码登录」时，本人点「扫码绑定」直接提示先打开开关，避免绑了也登不进 |

### 9.5 第三轮回归结果（实库 http://192.168.10.138:8069）

| 用例集 | 覆盖 | 结果 |
| --- | --- | --- |
| `wx_profile_test.py`（HTTP） | 未登录打绑定页被 303 拦到登录页 → 扫码登录进 30 → 绑定页带 `next` 且回跳地址正确 → 外部 `next` 被丢弃 → 手机确认后 `bound` → 字段落库 `demo-wx-30` → 资料页状态「已绑定」→ **已绑定再打开绑定页被拒 409** → **已绑定时绑定按钮动作报 UserError** → 解绑回到「未绑定」→ **解绑后可重新出码** → 重复解绑幂等 | 15 项全 PASS |
| `wx_profile_test2.py`（HTTP） | 普通用户 `?u=29` → 403；`?u=30` → 200 且目标为张敏；绑定落库；解绑清空；admin 在张敏资料页 `?u=30` → 200 且目标不是 Administrator | 10 项全 PASS |
| `wx_order_test.py` | 扫码登录 → 冲突拦截 → 登录态绑定 → 退出 → 再扫码 | 13 项全 PASS |
| `wx_bug_probe.py` / `wx_page_check.py` | 冲突提示、退出入口、绑定标题、页面提示 | 5 + 6 项全 PASS |

页面级核对（无头 Edge 走真实前端，非接口模拟）：张敏资料页「未绑定」→ 点「扫码绑定微信」→ 绑定页显示「绑定到账号 张敏」→ 模拟手机确认 → 自动跳回 `/odoo/users/30` → 页签「已绑定 / 昵称 张敏 / demo\*\*\*\*x-30 / 解除绑定」→ 点「解除绑定」并确认 → 回到「未绑定」，「扫码绑定」重新出现。

### 9.6 第四轮（已绑定不再出现「重新绑定」）

用户验收时指出：已绑定状态下「重新绑定」与「解除绑定」同时出现，等于允许在旧绑定没清掉的情况下直接叠加新身份，交互上也不该并列。改为「先解绑、后重绑」的单线流程：

| # | 改动 | 说明 |
| --- | --- | --- |
| 14 | 删除页签内「重新绑定」按钮 | 两个渠道的「重新绑定」全部移除；已绑定只留「解除绑定」，「扫码绑定」与「解除绑定」永远互斥，不会同时出现在同一渠道 |
| 15 | 页签说明文案改写 | 「要换一个微信/企业微信，先点「解除绑定」，解绑后再「扫码绑定」；已绑定时不会再出「扫码绑定」按钮，避免在旧绑定没清掉的情况下叠加新身份」 |
| 16 | 后端双保险（模型层） | `_open_bind()` 发现该渠道已绑定，直接 `UserError('该账号已绑定微信，请先点「解除绑定」，解绑后再重新扫码绑定。')`，即使有人用 RPC 直接调按钮动作也拦得住 |
| 17 | 后端双保险（路由层） | `bind_start` 若目标账号该渠道已绑定，返回 **409** 并提示先解绑，不再创建二维码会话（避免旧令牌仍在有效期时被重复确认） |
| 18 | 按钮位置与形态统一 | 两态按钮放进同一个 `o_row` 容器，紧跟状态徽章、排在字段之前，并统一为同尺寸块级按钮（扫码=`btn-primary`，解除=`btn-outline-danger`）。实测两态包围盒完全一致：`x=41 / y=489 / h=23`（张敏已绑定 vs 赵磊未绑定），解绑后「扫码绑定」原地复现，不再出现按钮位移或缩进错位 |

复核顺序（页面级、真实前端）：未绑定（只有「扫码绑定」）→ 扫码绑定 → 已绑定（只有「解除绑定」，企业微信渠道仍是未绑定+扫码绑定）→ 解除绑定（二次确认弹窗）→ 未绑定（「扫码绑定」回归）→ 再扫一次绑定成功 → 退出登录 → 登录页切「微信」渠道出码 → 手机确认 → 免密码进入张敏账号（`/odoo/discuss`，`uid=30`）。

> 注意：解绑会立即作废该身份的扫码登录能力，弹窗文案已明确提示；解绑与绑定各记一条日志，换人排查时按时间线可还原。
