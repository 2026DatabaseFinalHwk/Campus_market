"""把前端静态页面和三个业务模块放在同一个 Web 服务中。"""
from pathlib import Path
import mimetypes
import secrets

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from . import db, email_verification, pilot, sysu_sso
from .auth import auth_bp
from .common import ApiError
from .inbox import inbox_bp
from .market import market_bp
from .media import media_bp
from .trade import trade_bp


def create_app(config=None):
    frontend = Path(__file__).resolve().parents[1] / "frontend"
    mimetypes.add_type("text/javascript", ".js")
    app = Flask(__name__, static_folder=str(frontend), static_url_path="")
    app.config.from_mapping(
        SECRET_KEY=secrets.token_hex(32),
        SESSION_COOKIE_NAME="campus_market",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=256 * 1024,
        UPLOAD_DIR=Path(app.instance_path) / "uploads",
        DB_NAME="campus_market", DB_USER="root", DB_PORT=3306, DB_PASSWORD="",
        DEMO_VERIFICATION=False, EMAIL_REGISTRATION=False,
    )
    if config:
        app.config.update(config)
    if "PILOT_IDS" in app.config:
        if app.config["DEMO_VERIFICATION"]:
            raise ValueError("课程试用不能开启演示验证码")
        app.config["PILOT_IDS"] = pilot.validate_ids(app.config["PILOT_IDS"])
    email_verification.init_app(app)
    sysu_sso.init_app(app)
    pilot.init_public_trials(app)
    app.json.ensure_ascii = False
    app.teardown_appcontext(db.close_db)

    app.register_blueprint(media_bp)
    for blueprint in (auth_bp, market_bp, trade_bp, inbox_bp):
        app.register_blueprint(blueprint, url_prefix="/api")

    @app.get("/")
    def home():
        return app.send_static_file("index.html")

    @app.before_request
    def check_origin():
        if request.endpoint == "media.upload":
            request.max_content_length = 5 * 1024 * 1024
        # 浏览器写请求仅接受同源页面，保留无 Origin 的本机接口测试工具。
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            if origin and origin != request.host_url.rstrip("/"):
                raise ApiError(403, "INVALID_ORIGIN", "请从本站页面提交")

    @app.after_request
    def api_headers(response):
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(ApiError)
    def business_error(error):
        return jsonify(code=error.code, message=error.message), error.status

    @app.errorhandler(HTTPException)
    def http_error(error):
        if not request.path.startswith("/api/"):
            return error
        messages = {404: "接口不存在", 405: "请求方法不支持", 413: "请求数据过大"}
        return jsonify(code="HTTP_ERROR", message=messages.get(error.code, "请求未能完成")), error.code

    @app.errorhandler(500)
    def unexpected_error(error):
        return jsonify(code="SERVER_ERROR", message="服务暂时不可用，请检查后端终端"), 500

    return app
