"""在项目根目录运行 python -m unittest discover -s tests -p test_student_mail.py。"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json
import os
from pathlib import Path
import secrets
import smtplib
import ssl
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.app import create_app
from backend.common import ApiError
from backend.student_mail import Mailer, settings


class StudentMailTests(unittest.TestCase):
    def setUp(self):
        self.box = []
        self.mail = Mailer("smtp.example.com", 465, "shop@example.com", secrets.token_hex(16))
        self.app = create_app({"TESTING": True, "EMAIL_REGISTRATION": True,
                               "EMAIL_SENDER": lambda to, code: self.box.append((to, code))})
        self.codes = self.app.extensions["student_mail"]
        self.to = "student1@mail2.sysu.edu.cn"

    def test_modes(self):
        with self.assertRaises(ValueError):
            create_app(dict(EMAIL_REGISTRATION=True))
        with self.assertRaises(ValueError):
            create_app(dict(EMAIL_REGISTRATION=True, DEMO_VERIFICATION=True, EMAIL_SENDER=self.mail))
        client = create_app().test_client()
        self.assertEqual(client.post("/api/register/email/send", json={"school_email": self.to}).status_code, 403)
        with patch.dict(os.environ, {"CM_EMAIL_REGISTRATION": "1"}, clear=True):
            with self.assertRaises(ValueError):
                settings()
            with TemporaryDirectory() as td:
                os.environ["CREDENTIALS_DIRECTORY"] = td
                (Path(td)/"campus-smtp.json").write_text(json.dumps(asdict(self.mail)), encoding="utf-8")
                self.assertEqual(settings()["EMAIL_SENDER"], self.mail)
        self.assertNotIn(self.mail.password, repr(self.mail))

    def test_transport(self):
        with patch("smtplib.SMTP_SSL") as smtp:
            smtp.return_value.send_message.return_value = {}
            self.mail(self.to, "003002")
            client = smtp.return_value
            self.assertEqual(smtp.call_args.kwargs["context"].verify_mode, ssl.CERT_REQUIRED)
            client.login.assert_called_once_with(self.mail.sender, self.mail.password)
            msg = client.send_message.call_args.args[0]
            self.assertEqual(str(msg["To"]), self.to)
            self.assertIn("003002", msg.get_content())
            self.assertNotIn(self.mail.password, msg.as_string())
            client.quit.assert_called_once()
        with patch("smtplib.SMTP") as smtp:
            mailer = Mailer("smtp.example.com", 587, self.mail.sender, self.mail.password)
            smtp.return_value.starttls.side_effect = smtplib.SMTPNotSupportedError("STARTTLS unavailable")
            with self.assertRaises(smtplib.SMTPException):
                mailer(self.to, "012345")
            smtp.return_value.login.assert_not_called()
        with self.assertRaises(ValueError):
            Mailer(self.mail.host, 25, self.mail.sender, self.mail.password)

    def test_single_use_and_cooldown(self):
        with self.app.test_request_context():
            self.codes.send(self.to, "register:test")
            code = self.box[-1][1]
            with self.assertRaises(ApiError):
                self.codes.consume(self.to, "bind:test", code)
            def submit(_):
                try:
                    self.codes.consume(self.to, "register:test", code)
                    return True
                except ApiError:
                    return False
            with ThreadPoolExecutor(4) as pool:
                self.assertEqual(sum(pool.map(submit, range(8))), 1)
            with self.assertRaises(ApiError) as error:
                self.codes.send(self.to, "different")
            self.assertEqual(error.exception.status, 429)

    def test_limits_by_recipient_and_ip(self):
        with self.app.test_request_context(), patch("backend.email_verification.monotonic") as clock:
            for index in range(5):
                clock.return_value = index * 61
                self.codes.send(self.to, "owner")
            clock.return_value += 61
            with self.assertRaises(ApiError) as error:
                self.codes.send(self.to, "owner")
            self.assertEqual(error.exception.code, "MAIL_RATE_LIMIT")
            for n in range(15):
                self.codes.send(f"test{n}@mail2.sysu.edu.cn", "other")
            with self.assertRaises(ApiError):
                self.codes.send("extra@mail2.sysu.edu.cn", "another")
            clock.return_value += 3601
            self.codes.send(self.to, "owner")

    def test_failures_are_private(self):
        message = self.to + self.mail.password
        def fail(*args):
            raise OSError(message)
        self.app.config["EMAIL_SENDER"] = fail
        with self.assertLogs(self.app.logger, level="WARNING") as logs:
            result = self.app.test_client().post("/api/register/email/send", json={"school_email": self.to})
        self.assertEqual(result.status_code, 503)
        self.assertNotIn(self.mail.password, str(logs.output) + result.text)
        self.assertNotIn(self.to, str(logs.output) + result.text)
