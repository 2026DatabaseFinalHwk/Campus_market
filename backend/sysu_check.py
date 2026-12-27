"""独立的校内联调入口。仅在获批测试站运行，不加载集市应用或数据库配置。"""
from getpass import getpass, GetPassWarning
import secrets
import sys
import warnings

from flask import Flask, abort, redirect, render_template_string, request, session
from waitress import serve

from . import sysu_sso as sso


REPORT = {
    "ok": "已收到所需字段，用户类型和在校状态符合配置。",
    "incomplete": "校方返回的资料不完整，请核对申请的属性与格式。",
    "ineligible": "资料齐全，用户类型或在校状态与预期不一致。",
    "expired": "本次流程已失效，请在当前浏览器重新开始。",
    "denied": "已取消或未获授权。",
    "failed": "授权响应异常。请核对测试应用参数、回调地址及协议兼容性。",
    "unavailable": "认证服务暂不可用，请检查校内网络和校方服务状态。",
}

PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>集市 · 统一认证联调</title>
<style>
body{font:17px/1.7 system-ui;background:#f3f7f4;color:#173a30;margin:0}
main{max-width:32rem;margin:8vh auto;padding:2rem;background:white;border-radius:1rem}
h1{font-size:1.45rem}p{margin:1rem 0}small{color:#516b61}
a{display:inline-block;color:white;background:#106647;text-decoration:none;
padding:.65rem 1.15rem;border-radius:.6rem}
</style><main><small>校园集市 · 校内测试</small><h1>检查中大统一认证</h1>
<p>在学校测试站完成登录后，本页只报告字段是否齐全、身份条件是否匹配。不会创建集市账号或保存个人资料。</p>
{% if message %}<p role="status"><strong>{{ message }}</strong></p>{% endif %}
{% if fields %}<p>缺少或无法识别的字段　{{ fields|join('、') }}</p>{% endif %}
<a href="{{ login }}">前往学校测试站</a></main></html>"""


def create_check_app(provider):
    if not isinstance(provider, sso.Provider) or provider.environment != "test":
        raise ValueError("独立联调入口只接受校方测试环境")
    app = Flask(__name__, static_folder=None)
    app.config.update(SECRET_KEY=secrets.token_bytes(32), SESSION_COOKIE_NAME="__Host-cm-sysu-check",
                      SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
    flows = sso.LoginFlows()

    @app.before_request
    def check_host():
        if request.host_url.rstrip("/") != provider.origin:
            abort(400)

    @app.after_request
    def privacy(response):
        response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def page():
        result = session.pop("report", {})
        return render_template_string(PAGE, login=sso.LOGIN, message=REPORT.get(result.get("status")),
                                      fields=result.get("fields"))

    @app.get(sso.LOGIN)
    def begin():
        state, challenge = flows.begin("/")
        return redirect(provider.authorize(state, challenge))

    @app.get(sso.CALLBACK)
    def finish():
        fields = []
        try:
            flow = sso.consume_callback(provider, flows)
            data = sso.exchange_profile(provider, flow)
            fields = provider.missing_fields(data)
            provider.student_id(data)
            result = "ok"
        except sso.SSOError as exc:
            result = str(exc) if str(exc) in REPORT else "failed"
        except Exception:
            result = "unavailable"
        # 只向当前浏览器传递一次检查结论，不记录学校返回值、授权码、令牌或错误正文。
        session["report"] = {"status": result, "fields": fields}
        return redirect("/", code=303)

    return app


def main():
    if not sys.stdin.isatty():
        sys.exit("请在校内测试机的交互式终端输入本项目获批的测试参数。")
    print("仅供校方批准的测试应用联调。请勿输入个人密码或生产应用参数。")
    callback = input("已登记的完整 HTTPS 测试回调地址 > ").strip()
    client = input("测试 client_id > ").strip()
    identity = input("校方确认的学生 identity 精确值 > ").strip()
    status = input("校方确认的在校 umsStatus 精确值 > ").strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            secret = getpass("测试 client_secret（隐藏输入）> ")
            provider = sso.Provider(client, secret, callback, identity, status, "test")
        except (GetPassWarning, ValueError):
            sys.exit("终端不支持隐藏输入或测试配置不完整，未启动。")
    app = create_check_app(provider)
    print(f"请通过校内 HTTPS 代理访问 {provider.origin}/ ，按 Ctrl+C 结束。")
    serve(app, host="127.0.0.1", port=5011, url_scheme="https", expose_tracebacks=False)


if __name__ == "__main__":
    main()
