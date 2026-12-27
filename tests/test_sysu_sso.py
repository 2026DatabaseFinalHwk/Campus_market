"""统一认证离线验收，仅使用模拟校方响应、独立测试域名及临时参数。"""
from base64 import urlsafe_b64encode
from dataclasses import asdict, replace
from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from backend.app import create_app
from backend import sysu_sso as sso
from backend.sysu_check import create_check_app

ORIGIN = "https://market.example.test"
STUDENT = {"id": "test", "attributes": {"campusId": "001", "identity": "学生", "umsStatus": "在读"}}


def provider():
    return sso.Provider("local-test", token_urlsafe(32), ORIGIN + sso.CALLBACK, "学生", "在读", "production")


def params(response):
    return parse_qs(urlsplit(response.location).query)


class School(unittest.TestCase):
    def test_transport(self):
        p = provider()
        self.assertNotIn(p.client_secret, repr(p))

        def answer(data):
            reply = Mock(status=200)
            reply.read.return_value = json.dumps(data).encode()
            conn = Mock()
            conn.getresponse.return_value = reply
            return conn

        first = answer({"access_token": "temporary", "token_type": "bearer"})
        second = answer(STUDENT)
        with patch.object(sso, "HTTPSConnection", side_effect=[first, second]) as client:
            result = p.profile("test-code", "verifier")
        self.assertEqual(result, STUDENT)
        self.assertEqual([args.args[0] for args in client.call_args_list], ["cas.sysu.edu.cn"] * 2)
        post = first.request.call_args.args
        self.assertEqual(post[:2], ("POST", "/esc-sso/oauth2.0/accessToken"))
        self.assertEqual(parse_qs(post[2]), {"client_id": [p.client_id], "client_secret": [p.client_secret],
                        "code": ["test-code"], "redirect_uri": [p.callback_url],
                        "grant_type": ["authorization_code"], "code_verifier": ["verifier"]})
        self.assertEqual(second.request.call_args.args, ("GET", "/esc-sso/oauth2.0/profile"))
        self.assertEqual(second.request.call_args.kwargs["headers"]["Authorization"], "Bearer temporary")
        for conn in (first, second):
            conn.close.assert_called_once()

    def test_never_forward_credentials_or_log_body(self):
        p = provider()
        for status, data in [(302, b""), (400, b"bad"), (503, b""), (200, b"[]"), (200, b"x"*65537),
                             (200, b"invalid"), (200, b'{"error":"bad"}'), (200, b'{"access_token":"a"}')]:
            with self.subTest(status=status), patch.object(sso, "HTTPSConnection") as client:
                res = client.return_value.getresponse.return_value
                res.status = status
                res.read.return_value = data
                with self.assertRaises(sso.SSOError) as exc:
                    p.profile("test-code", "test-verifier")
                self.assertIn(str(exc.exception), ("failed", "unavailable"))
                self.assertEqual(client.call_count, 1)

    def test_enrolment(self):
        p = provider()
        self.assertEqual(p.student_id(STUDENT), "001")
        self.assertEqual(p.student_id(dict(STUDENT, attributes={k: [v] for k, v in STUDENT["attributes"].items()})), "001")
        for fields in ({"identity": "教职工"}, {"umsStatus": ["在读", "毕业"]}, {"campusId": "1 2"}, {"campusId": ""}):
            with self.assertRaises(sso.SSOError):
                p.student_id(dict(STUDENT, attributes={**STUDENT["attributes"], **fields}))
        for bad in ({}, {"id": "netid"}, {"attributes": STUDENT["attributes"]}):
            with self.assertRaises(sso.SSOError):
                p.student_id(bad)

    def test_configuration(self):
        p = provider()
        for url in (ORIGIN, ORIGIN.replace("https", "http") + sso.CALLBACK, p.callback_url + "?x=1",
                    p.callback_url + "/", "https://user@market.example.test" + sso.CALLBACK):
            with self.assertRaises(ValueError):
                replace(p, callback_url=url)
        with patch.dict(os.environ, {}, clear=True), TemporaryDirectory() as d:
            self.assertEqual(sso.settings(), {})
            os.environ.update(CM_SYSU_SSO="enabled", CREDENTIALS_DIRECTORY=d)
            with self.assertRaises(ValueError):
                sso.settings()
            (Path(d) / "campus-sysu.json").write_text(json.dumps(asdict(p)), encoding="utf8")
            self.assertEqual(sso.settings()["SYSU_PROVIDER"], p)
        for config in ({"DEMO_VERIFICATION": True}, {"EMAIL_REGISTRATION": True}, {},
                       {"SYSU_PROVIDER": replace(p, environment="test")}):
            with self.assertRaises(ValueError):
                create_app(dict(config, SYSU_SSO="enabled"))


class Login(unittest.TestCase):
    def setUp(self):
        self.provider = provider()
        self.app = create_app(dict(TESTING=True, SYSU_SSO="enabled", SYSU_PROVIDER=self.provider))
        self.client = self.app.test_client()
        self.transport = patch.object(sso.Provider, "profile", return_value=STUDENT)
        self.profile = self.transport.start()
        self.addCleanup(self.transport.stop)

    def start(self, target="/"):
        r = self.client.get(sso.LOGIN, base_url=ORIGIN, query_string={"return_to": target})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        for flag in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(flag, r.headers["Set-Cookie"])
        self.assertNotIn(self.provider.client_secret, r.location)
        self.assertEqual(params(r)["code_challenge_method"], ["S256"])
        return params(r)["state"][0], params(r)["code_challenge"][0]

    def finish(self, state, client=None, origin=ORIGIN, **args):
        return (client or self.client).get(sso.CALLBACK, base_url=origin, query_string={"state": state, **args})

    def test_browser_bound_and_consumed_once(self):
        path = "/market/product.html?id=7"
        state, challenge = self.start(path)
        self.assertEqual(params(self.finish(state, self.app.test_client(), code="local"))["sso_error"], ["expired"])
        self.assertEqual(params(self.finish(state, origin="https://wrong.example.test", code="local"))["sso_error"], ["expired"])
        self.profile.assert_not_called()
        with patch.object(sso, "_student_account", return_value={}) as save, patch("backend.auth._open_session") as login:
            r = self.finish(state, code="local")
            self.assertEqual((r.status_code, r.location), (303, path))
            save.assert_called_once_with("001")
            login.assert_called_once_with({}, sysu_login=True)
        verifier = self.profile.call_args.args[1]
        self.assertEqual(urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="), challenge)
        self.assertEqual(params(self.finish(state, code="local"))["sso_error"], ["expired"])
        self.profile.assert_called_once()

    def test_timeout_and_incomplete_callbacks(self):
        with patch.object(sso, "monotonic", return_value=0):
            state, _ = self.start()
        with patch.object(sso, "monotonic", return_value=sso.FLOW_SECONDS):
            self.assertEqual(params(self.finish(state, code="x"))["sso_error"], ["expired"])
        for args in ({}, {"code": ["one", "two"]}, {"error": "access_denied"}):
            state, _ = self.start()
            self.assertIn("sso_error", params(self.finish(state, **args)))
        self.profile.assert_not_called()

    def test_local_targets(self):
        for target in ("https://other.test", "//other.test", "///other.test", "/\\other.test", "/%2fother",
                       "/api/me", "/market/login.html", "/../", "/\n", "x"):
            self.assertEqual(sso._destination(target), "/")
        self.assertEqual(sso._destination("/trade/checkout.html?id=2"), "/trade/checkout.html?id=2")

    def test_no_pilot(self):
        options = self.client.get("/api/auth/options", base_url=ORIGIN).json
        self.assertEqual(options, {"demo": False, "pilot": False, "sysu_sso": "enabled"})
        self.assertEqual(self.client.post("/api/login", base_url=ORIGIN,
                         json={"username": "demo_admin", "password": "unused"}).status_code, 403)
        pending = create_app(dict(TESTING=True, SYSU_SSO="pending")).test_client()
        self.assertEqual(params(pending.get(sso.LOGIN, base_url=ORIGIN))["sso_error"], ["unavailable"])
        self.profile.assert_not_called()


class TestEndpoint(unittest.TestCase):
    def setUp(self):
        self.config = replace(provider(), environment="test")
        self.client = create_check_app(self.config).test_client()

    def test_isolated(self):
        with self.assertRaises(ValueError):
            create_check_app(provider())
        self.assertEqual(self.client.get("/", base_url="https://other.example.test").status_code, 400)
        for path in ("/api/me", "/api/register", "/api/products", "/api/auth/options"):
            self.assertEqual(self.client.get(path, base_url=ORIGIN).status_code, 404)

    @patch("backend.db.connect", side_effect=AssertionError("unexpected database connection"))
    @patch.object(sso.Provider, "profile")
    def test_no_profile_or_token_in_report(self, profile, database):
        attrs = dict(STUDENT["attributes"], campusId="SYNTHETIC00022")
        for record, expected in [
            ({"id": "PRIVATE_NETID", "attributes": attrs}, "已收到所需字段"),
            ({"id": "PRIVATE_NETID"}, "campusId、identity、umsStatus"),
            ({"id": "PRIVATE_NETID", "attributes": dict(attrs, identity="教职工")}, "与预期不一致"),
            ({"id": "PRIVATE_NETID", "attributes": dict(attrs, umsStatus=["在读", "毕业"])}, "无法识别的字段　umsStatus"),
        ]:
            profile.return_value = record
            start = self.client.get(sso.LOGIN, base_url=ORIGIN)
            self.assertEqual(urlsplit(start.location).hostname, "iamssso.sysu.edu.cn")
            self.assertIn("__Host-cm-sysu-check=", start.headers["Set-Cookie"])
            query = {"state": params(start)["state"][0], "code": "AUTH_CODE_TEST"}
            done = self.client.get(sso.CALLBACK, base_url=ORIGIN, query_string=query)
            self.assertEqual((done.status_code, done.location), (303, "/"))
            self.assertEqual(done.headers["Referrer-Policy"], "no-referrer")
            self.assertEqual(done.headers["Cache-Control"], "no-store")
            cookie = done.headers["Set-Cookie"].split(";", 1)[0].split("=", 1)[1]
            app = self.client.application
            report = app.session_interface.get_signing_serializer(app).loads(cookie)
            self.assertEqual(set(report), {"report"})
            body = self.client.get("/", base_url=ORIGIN).get_data(as_text=True)
            self.assertIn(expected, body)
            for value in ("PRIVATE_NETID", "SYNTHETIC00022", "AUTH_CODE_TEST", self.config.client_secret):
                self.assertNotIn(value, body + str(report))
            self.assertNotIn(expected, self.client.get("/", base_url=ORIGIN).get_data(as_text=True))
            self.client.get(sso.CALLBACK, base_url=ORIGIN, query_string=query)
            self.assertIn("已失效", self.client.get("/", base_url=ORIGIN).get_data(as_text=True))
        self.assertEqual(profile.call_count, 4)
        database.assert_not_called()


if __name__ == "__main__":
    unittest.main()
