"""交易模块。由应用入口统一挂载到 /api。"""

from flask import Blueprint

trade_bp = Blueprint("trade", __name__)

# 先创建蓝图，再加载各模块中的路由装饰器。
from . import admin, management, messages, orders, protection, wallet  # noqa: E402,F401
