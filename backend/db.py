"""每个 Flask 请求独享一个数据库连接，处理完成后关闭。"""
from contextlib import contextmanager

import pymysql
from flask import current_app, g
from pymysql.constants import SERVER_STATUS


def connect(config, *, select_database=True):
    return pymysql.connect(
        host="127.0.0.1",
        port=config["DB_PORT"],
        user=config["DB_USER"],
        password=config["DB_PASSWORD"],
        database=config["DB_NAME"] if select_database else None,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        # 钱包过程自己管理事务，不要再在 CALL 的外面打开事务。
        autocommit=True,
        init_command="SET SESSION time_zone = '+08:00'",
        connect_timeout=5,
        read_timeout=25,
        write_timeout=15,
    )


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config)
    return g.db


@contextmanager
def read_snapshot():
    """同一请求内的多次读取共用 InnoDB 快照，不给写入加行锁。禁止嵌套进写事务。"""
    db = get_db()
    # MySQL 的 START TRANSACTION 会隐式提交已有事务。
    if db.server_status & SERVER_STATUS.SERVER_STATUS_IN_TRANS:
        raise RuntimeError("请在已有事务中直接使用原游标")
    with db.cursor() as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        try:
            yield cur
        except Exception:
            db.rollback()
            raise
        else:
            db.commit()


def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()
