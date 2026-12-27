"""Cookie 策略（源自原项目 store.py 同名函数，MIT 许可证见 LICENSE）。"""
from __future__ import annotations

import time


# 登录会话存在性检查；可用性仍须经上游认证（与 engine 一致）
# hatch_vml 是可选工作区令牌，缺失不能据此拒绝会话导入
ESSENTIAL_COOKIES = ("hatch_sess",)
ONE_TAP_COOKIE = "__Host-hatch_one_tap"
DEVICE_COOKIE = "hatch_native_auth_device"

# 登录态瞬时握手 cookie（仅在 /api/auth/native/* 10 分钟窗口内使用，落盘保存会残留负有效期垃圾）
EPHEMERAL_AUTH_COOKIES = frozenset({
    "hatch_native_auth_csrf",
    "hatch_native_auth_state",
    "hatch_native_auth_temp",
    "hatch_native_auth_save_login",
    "hatch_native_auth_provider_sso",
    "hatch_native_auth_provider_disclosure",
    "hatch_native_auth_provider_completion",
    "oauth_csrf_token",
    "hatch_post_login_oauth_url",
})

# One-Tap 静默免密续签提前量：
#   - hatch_sess 寿命 30 天（/api/session 仅续签 48h hatch_vml，不延长 hatch_sess），剩 <15 天提前续签
#   - hatch_native_auth_device 寿命 30 天，剩 <15 天提前续签
#   - __Host-hatch_one_tap 寿命 90 天，剩 <30 天提前续签
SESS_RENEW_THRESHOLD = 15 * 86400
DEVICE_RENEW_THRESHOLD = 15 * 86400
ONETAP_RENEW_THRESHOLD = 30 * 86400


def _is_pos(v) -> bool:
    try:
        return int(v) > 0
    except (TypeError, ValueError):
        return False


def clean_auth_cookies(cookies: dict | None,
                       cookies_exp: dict | None = None) -> tuple[dict, dict]:
    """清理瞬时认证握手 cookie 与无效过期时间戳，保留有效业务及免密续签凭据。"""
    ck = {k: v for k, v in (cookies or {}).items()
          if v and k not in EPHEMERAL_AUTH_COOKIES}
    ce = {k: int(v) for k, v in (cookies_exp or {}).items()
          if _is_pos(v) and k not in EPHEMERAL_AUTH_COOKIES}
    return ck, ce


def needs_one_tap_renewal(cookies: dict | None,
                          cookies_exp: dict | None = None,
                          now: float | None = None) -> bool:
    """判断账号是否具备 __Host-hatch_one_tap 且已进入静默免密续签窗口。"""
    ck = cookies or {}
    if not ck.get(ONE_TAP_COOKIE):
        return False
    ce = cookies_exp or {}
    now_ts = int(time.time() if now is None else now)
    ot_exp = ce.get(ONE_TAP_COOKIE)
    if _is_pos(ot_exp) and int(ot_exp) <= now_ts:
        return False
    if not ck.get("hatch_sess"):
        return True
    sess_exp = ce.get("hatch_sess")
    if _is_pos(sess_exp) and (int(sess_exp) - now_ts) < SESS_RENEW_THRESHOLD:
        return True
    dev_exp = ce.get(DEVICE_COOKIE)
    if ck.get(DEVICE_COOKIE) and _is_pos(dev_exp) and (int(dev_exp) - now_ts) < DEVICE_RENEW_THRESHOLD:
        return True
    if _is_pos(ot_exp) and (int(ot_exp) - now_ts) < ONETAP_RENEW_THRESHOLD:
        return True
    return False


# hatch_vml 固定约 2 天（由 /api/session 续签），hatch_sess 固定 30 天（由 One-Tap 免密续签）。
# 账号实际可用截止时间取决于两者中较早到期的一条，避免 hatch_sess 临期时仍虚报「剩 48 小时」。
VML_TTL = 2 * 86400


def min_expiry(cookies_exp: dict | None) -> int | None:
    """核心 cookie 里最早过期的那个（通用兜底，不区分哪条决定寿命）。"""
    if not cookies_exp:
        return None
    vals = []
    for name in ESSENTIAL_COOKIES:
        v = cookies_exp.get(name)
        try:
            v = int(v)
        except (TypeError, ValueError):
            continue
        if v > 0:
            vals.append(v)
    if not vals:
        for v in cookies_exp.values():
            try:
                v = int(v)
            except (TypeError, ValueError):
                continue
            if v > 0:
                vals.append(v)
    return min(vals) if vals else None


def account_expiry(cookies_exp: dict | None,
                   base_ts: int | None = None) -> int | None:
    """账号实际失效时间。

    优先级：
      1) hatch_vml 的真实 expires（最准）；
      2) 拿不到就用 base_ts(导入/同步时刻) + VML_TTL 估算 —— 因为寿命就是 2 天；
      3) 都没有再退回核心 cookie 最早过期。
    """
    ce = cookies_exp or {}
    vml = ce.get("hatch_vml")
    sess = ce.get("hatch_sess")
    if _is_pos(vml):
        exp = int(vml)
    elif base_ts:
        exp = int(base_ts) + VML_TTL
    else:
        exp = min_expiry(ce)
    if _is_pos(sess):
        sess_ts = int(sess)
        exp = min(exp, sess_ts) if exp is not None else sess_ts
    return exp


