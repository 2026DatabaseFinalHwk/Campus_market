"""商品照片与头像共用 JPEG 校验、解码和重新编码，只在数据库保存相对 URL。"""
import re
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from flask import Blueprint, current_app, request, send_from_directory, session, url_for

from .auth import require_user, require_verified_student
from .common import ApiError
from .db import get_db

media_bp = Blueprint("media", __name__)


def _folder():
    return Path(current_app.config["UPLOAD_DIR"]) / current_app.config["DB_NAME"]


def _save_jpeg(folder, *, avatar=False):
    if request.mimetype != "image/jpeg":
        raise ApiError(400, "INVALID_IMAGE", "请提交浏览器压缩后的 JPEG 图片")
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise ApiError(503, "IMAGE_SUPPORT_MISSING", "服务器尚未安装 Pillow，请先使用示例图或图片网址") from None

    raw = request.get_data(cache=False)
    try:
        with Image.open(BytesIO(raw), formats=("JPEG",)) as source:
            if max(source.size) > 1600:
                raise ApiError(400, "INVALID_IMAGE", "图片最长边不能超过 1600 像素")
            buf = BytesIO()
            rgb = ImageOps.exif_transpose(source).convert("RGB")
            if avatar:
                side = min(512, *rgb.size)
                rgb = ImageOps.fit(rgb, (side, side), method=Image.Resampling.LANCZOS)
            # 不复制原始文件的 EXIF、文件名或地理位置。
            rgb.save(buf, format="JPEG", quality=88)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ApiError(400, "INVALID_IMAGE", "无法读取图片，请重新选择") from None
    folder.mkdir(parents=True, exist_ok=True)
    image_id = uuid4()
    with (folder / f"{image_id}.jpg").open("xb") as out:
        out.write(buf.getbuffer())
    return image_id


@media_bp.post("/api/images")
def upload():
    require_verified_student()
    return {"image_url": url_for("media.photo", image_id=_save_jpeg(_folder()))}, 201


def _remove_avatar(path):
    match = re.fullmatch(r"/uploads/avatars/([0-9a-f-]{36}\.jpg)", path or "")
    if match:
        try:
            (_folder() / "avatars" / match.group(1)).unlink(missing_ok=True)
        except OSError:
            current_app.logger.warning("旧头像暂时无法清理")


@media_bp.route("/api/avatar", methods=["POST", "DELETE"])
def avatar():
    user = require_user()
    previous = user["avatar_url"]
    url = None
    if request.method == "POST":
        request.max_content_length = 5 * 1024 * 1024
        key = _save_jpeg(_folder() / "avatars", avatar=True)
        url = url_for("media.avatar_image", image_id=key)
    elif previous is None:
        return {"avatar_url": None}

    try:
        with get_db().cursor() as cursor:
            # 避免两个同时到达的上传请求覆盖彼此。<=> 支持旧头像为空的情况。
            cursor.execute(
                """UPDATE users SET avatar_url = %s
                   WHERE user_id = %s AND avatar_url <=> %s
                     AND session_version = %s AND is_suspended = 0""",
                (url, user["user_id"], previous, session["session_version"]),
            )
            if cursor.rowcount != 1:
                raise ApiError(409, "AVATAR_CHANGED", "资料已变更，请刷新后再试")
    except Exception:
        _remove_avatar(url)
        raise
    _remove_avatar(previous)
    return ({"avatar_url": url, "image_url": url}, 201) if url else {"avatar_url": None}


@media_bp.get("/uploads/avatars/<uuid:image_id>.jpg")
def avatar_image(image_id):
    with get_db().cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM users WHERE avatar_url = %s AND is_suspended = 0 LIMIT 1",
            (url_for("media.avatar_image", image_id=image_id),),
        )
        if not cursor.fetchone():
            raise ApiError(404, "AVATAR_NOT_FOUND", "头像不存在")
    response = send_from_directory(_folder() / "avatars", f"{image_id}.jpg", mimetype="image/jpeg")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@media_bp.get("/uploads/<uuid:image_id>.jpg")
def photo(image_id):
    response = send_from_directory(_folder(), f"{image_id}.jpg", mimetype="image/jpeg")
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
