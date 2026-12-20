"""ECS 独立内测入口。系统服务只在本机监听，TLS 由 Nginx 终止。"""
from threading import Event, Thread

from waitress import serve

from .__main__ import check_database, monitor_expiry, settings
from .app import create_app


def run():
    config = settings()
    if not config.get("SECRET_KEY") or ("PILOT_IDS" not in config and not config.get("EMAIL_REGISTRATION")
                                        and not config.get("SYSU_SSO")):
        raise RuntimeError("请配置课程账号、统一认证或邮箱注册，以及独立的会话密钥")
    config.update(SESSION_COOKIE_SECURE=True,
                  SESSION_COOKIE_NAME=("campus_sysu" if config.get("SYSU_SSO") else
                                       "campus_pilot" if "PILOT_IDS" in config else "campus_market"))
    check_database(config)
    app = create_app(config)
    stop = Event()
    worker = Thread(target=monitor_expiry, args=(app, stop), daemon=True, name="order-expiry")
    worker.start()
    try:
        serve(app, host="127.0.0.1", port=5000, url_scheme="https", expose_tracebacks=False,
              trusted_proxy="127.0.0.1", trusted_proxy_count=1, trusted_proxy_headers={"x-forwarded-for"})
    finally:
        stop.set()
        worker.join(timeout=5)


if __name__ == "__main__":
    run()
