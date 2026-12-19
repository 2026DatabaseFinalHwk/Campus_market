"""运行 python tests/verify_backend.py，在新建的随机临时库中验收 HTTP 接口。"""
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.__main__ import settings
from backend.app import create_app
from backend.db import connect
from backend.demo import install
from backend_flow import verify
from profile_flow import verify as verify_profile
from management_flow import verify as verify_management
from extended_flow import verify as verify_extended
from notification_flow import verify as verify_notifications
from fulfillment_flow import verify as verify_fulfillment
from report_flow import verify as verify_reports


def run(config):
    name = "cm_api_test_" + uuid4().hex
    with connect(config, select_database=False) as admin, admin.cursor() as cur:
        try:
            install(cur, name)
            app = create_app(dict(config, DB_NAME=name, TESTING=True, ISOLATED_TEST_DB=True,
                                  DEMO_VERIFICATION=True))
            total = verify(app) + verify_profile(app) + verify_management(app) + verify_extended(app)
            total += verify_fulfillment(app) + verify_reports(app) + verify_notifications(app)
            print(f"PASS · {total} 次接口请求及交易核账通过")
        finally:
            cur.execute("SELECT DATABASE() AS current_db")
            if cur.fetchone()["current_db"] == name:
                cur.execute(f"DROP DATABASE {name}")


if __name__ == "__main__":
    run(settings())
