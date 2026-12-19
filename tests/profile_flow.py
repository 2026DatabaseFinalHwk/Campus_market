"""在隔离库校验资料、头像和多设备会话。测试始终创建自己的临时账号。"""
from io import BytesIO
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from PIL import Image

from backend.db import get_db


def verify(app):
    if not (app.testing and app.config.get("ISOLATED_TEST_DB")):
        raise RuntimeError("资料测试只允许在隔离库中运行")
    first, other = app.test_client(), app.test_client()
    count = 0

    def check(client, method, path, status=200, **options):
        nonlocal count
        with client.open(path, method=method, **options) as response:
            count += 1
            if response.status_code != status:
                raise AssertionError(f"{method} {path} 预期 {status}，实际 {response.status_code}")
            if response.mimetype == "image/jpeg":
                return response.data
            return response.get_json()

    def ensure(ok, hint):
        if not ok:
            raise AssertionError(hint)

    login = {"username": "profile_" + uuid4().hex, "password": token_urlsafe(16)}
    check(first, "PATCH", "/api/me", 401, json={"nickname": "测试"})
    check(first, "POST", "/api/avatar", 401)
    check(first, "POST", "/api/register", 201, json={**login, "nickname": "同学甲"})
    me = check(first, "POST", "/api/login", json=login)
    check(other, "POST", "/api/login", json=login)
    ensure(me["is_verified"] is False, "未认证用户也可以编辑资料")
    ensure(not {"password_hash", "session_version", "school_email", "student_id"} & me.keys(),
           "个人资料不可包含登录凭据和认证原始信息")
    profile = {"nickname": "热爱读书", "bio": "喜欢历史和科幻。\n欢迎换书！", "campus": "东校园"}
    check(first, "PATCH", "/api/me", json=profile)
    seen = check(other, "GET", "/api/me")
    ensure(all(seen[k] == v for k, v in profile.items()), "其他设备应能读取最新资料")
    for invalid in ({"role": "admin"}, {"nickname": "  "}, {"campus": "不存在"},
                    {"bio": "甲" * 201}, {"avatar_url": "file:///a.jpg"}):
        check(first, "PATCH", "/api/me", 400, json=invalid)
    updated = check(first, "PATCH", "/api/me", json={"bio": "", "campus": None})
    ensure(updated["nickname"] == profile["nickname"] and updated["campus"] is None
           and updated["bio"] is None, "保留未提交的字段，清除可选字段")

    with TemporaryDirectory() as folder, patch.dict(app.config, UPLOAD_DIR=folder):
        raw = BytesIO()
        photo = Image.new("RGB", (900, 600), "green")
        exif = photo.getexif()
        exif[0x010F] = "sample-device"
        photo.save(raw, format="JPEG", exif=exif.tobytes())
        check(first, "POST", "/api/avatar", 400, data=b"invalid", content_type="image/jpeg")
        saved = check(first, "POST", "/api/avatar", 201, data=raw.getvalue(), content_type="image/jpeg")
        url = saved["avatar_url"]
        ensure(check(other, "GET", "/api/me")["avatar_url"] == url, "头像没有保存")
        with Image.open(BytesIO(check(other, "GET", url))) as img:
            ensure(img.size == (512, 512) and not img.getexif(), "头像应裁剪为方形并移除元数据")
        check(first, "DELETE", "/api/avatar")
        check(other, "GET", url, 404)
        ensure(check(other, "GET", "/api/me")["avatar_url"] is None, "移除头像应同步")

    new_password = token_urlsafe(16)
    check(first, "POST", "/api/me/password", 400, json={"old_password": "wrong", "new_password": new_password})
    check(first, "POST", "/api/me/password", json={"old_password": login["password"], "new_password": new_password})
    check(first, "GET", "/api/me", 401)
    check(other, "GET", "/api/me", 401)
    check(first, "POST", "/api/login", 401, json=login)
    login["password"] = new_password
    check(first, "POST", "/api/login", json=login)
    with app.app_context(), get_db().cursor() as cursor:
        cursor.execute("UPDATE users SET is_suspended=1, session_version=session_version+1 WHERE user_id=%s",
                       (me["user_id"],))
    denied = check(first, "GET", "/api/me", 403)
    ensure(denied["code"] == "ACCOUNT_SUSPENDED", "停用应即时生效")
    check(first, "GET", "/api/me", 401)
    check(other, "POST", "/api/login", 403, json=login)
    with app.app_context(), get_db().cursor() as cursor:
        cursor.execute("UPDATE users SET is_suspended=0, session_version=session_version+1 WHERE user_id=%s",
                       (me["user_id"],))
    check(first, "POST", "/api/login", json=login)
    return count
