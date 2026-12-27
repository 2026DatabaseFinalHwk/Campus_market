"""在临时目录模拟内测站升级，所有服务操作和 HTTP 请求均由替身处理。"""
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from deploy import course_install as installer


class PilotUpdate(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.live = self.root / "opt" / "campus-market-pilot"
        self.candidate = self.live.parent / "staging" / "site"
        for folder, version in ((self.live, "old"), (self.candidate, "new")):
            folder.mkdir(parents=True)
            (folder / "version").write_text(version, encoding="utf-8")

        self.events = []

        def service(action, unit):
            self.assertEqual(unit, installer.UNIT)
            self.events.append((action, self.version(self.live)))

        self.ready = Mock(return_value=0)  # 允许当前没有在售商品。
        self.verify = Mock()
        mocks = patch.multiple(installer, LIVE=self.live, system=service,
                               ready=self.ready, verify_served=self.verify)
        mocks.start()
        self.addCleanup(mocks.stop)

    @staticmethod
    def version(folder):
        return (folder / "version").read_text(encoding="utf-8")

    def lookup(self, name, uid=0, mode=0o700):
        # 本地可能运行于 Windows 或非 root 用户，模拟 ECS 上备份目录的属主和权限。
        original = Path.stat

        def metadata(path, **kwargs):
            actual = original(path, **kwargs)
            if path == self.live.parent / name and kwargs.get("follow_symlinks", True):
                return SimpleNamespace(st_uid=uid, st_mode=stat.S_IFMT(actual.st_mode) | mode)
            return actual

        posix = SimpleNamespace(name="posix", geteuid=lambda: 0)
        with patch.object(installer, "os", posix), patch.object(Path, "stat", metadata):
            return installer.backup_site(name)

    def test_switch_keeps_previous_site_for_manual_rollback(self):
        previous = installer.switch_release(self.candidate)
        self.assertRegex(previous, r"^\.cm-previous-[a-z0-9_]{8}\Z")
        saved = self.lookup(previous)
        self.assertEqual(saved, self.live.parent / previous / "site")
        self.assertEqual(self.version(saved), "old")
        self.assertEqual(self.version(self.live), "new")
        self.assertEqual(self.events, [("stop", "old"), ("start", "new")])
        self.ready.assert_called_once_with()
        self.verify.assert_called_once_with(self.live)

        undo = installer.switch_release(saved)
        self.assertNotEqual(undo, previous)
        self.assertEqual(self.version(self.live), "old")
        self.assertEqual(self.version(self.lookup(undo)), "new")
        self.assertEqual(self.events[2:], [("stop", "new"), ("start", "old")])

    def assert_failed_switch_restored(self):
        with self.assertRaises(RuntimeError):
            installer.switch_release(self.candidate)
        self.assertEqual(self.version(self.live), "old")
        self.assertEqual(self.events, [("stop", "old"), ("start", "new"),
                                       ("stop", "new"), ("start", "old")])
        self.assertEqual(self.ready.call_count, 2)
        self.verify.assert_called_with(self.live)

    def test_unhealthy_service_restores_previous_site(self):
        self.ready.side_effect = [RuntimeError("服务未就绪"), 0]
        self.assert_failed_switch_restored()

    def test_stale_assets_restore_previous_site(self):
        self.verify.side_effect = [RuntimeError("静态资源版本不一致"), None]
        self.assert_failed_switch_restored()

    def test_failed_second_rename_still_restarts_previous_site(self):
        rename = Path.rename

        def fail_candidate(source, target):
            if source == self.candidate and target == self.live:
                raise OSError("模拟新目录改名失败")
            return rename(source, target)

        with patch.object(Path, "rename", fail_candidate):
            with self.assertRaises(OSError):
                installer.switch_release(self.candidate)
        self.assertEqual(self.version(self.live), "old")
        self.assertEqual(self.version(self.candidate), "new")
        self.assertEqual(self.events, [("stop", "old"), ("start", "old")])
        self.ready.assert_called_once_with()
        self.verify.assert_called_once_with(self.live)

    def test_rejects_invalid_backup_names_even_when_site_exists(self):
        valid = ".cm-previous-abcd_123"
        (self.live.parent / valid / "site").mkdir(parents=True)
        self.assertEqual(self.lookup(valid), self.live.parent / valid / "site")
        (self.root / valid / "site").mkdir(parents=True)
        (self.live.parent / ".cm-previous-abcd_1234" / "site").mkdir(parents=True)
        for name in ("", ".", "..", "../" + valid, str(self.root / valid), valid + "/site",
                     valid + "/../" + valid, valid + "\n", valid[:-1], valid + "4",
                     ".cm-previous-ABCDEFGH", ".cm-previous-abc-defg"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.lookup(name)

    def test_rejects_untrusted_backup_directories(self):
        name = ".cm-previous-abcd_123"
        folder = self.live.parent / name
        (folder / "site").mkdir(parents=True)
        for uid, mode in ((1000, 0o700), (0, 0o750), (0, 0o701)):
            with self.subTest(uid=uid, mode=mode), self.assertRaises(ValueError):
                self.lookup(name, uid, mode)
        for link in (folder, folder / "site"):
            with self.subTest(link=link), patch.object(Path, "is_symlink", lambda path: path == link):
                with self.assertRaises(ValueError):
                    self.lookup(name)


class PilotPreflight(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.live = root / "pilot"
        self.candidate = root / "candidate"
        self.drop = root / "zz-course.conf"
        self.ids = {"admin": 1, "buyer": 2, "seller": 3}
        (self.candidate / "database").mkdir(parents=True)
        (self.candidate / "database/reconcile_wallets.sql").touch()
        self.options = {"demo": False, "pilot": True}
        self.client = Mock()
        self.client.get.side_effect = [
            SimpleNamespace(get_json=lambda: self.options),
            SimpleNamespace(status_code=200, get_json=lambda: {"total": 0}),
        ]
        self.factory = Mock()
        self.factory.return_value.test_client.return_value = self.client
        self.database = Mock()
        self.directory = Mock(return_value=str(self.live) + "\n")
        self.system, self.switch, self.validate = Mock(), Mock(), Mock()
        self.ready, self.verify = Mock(return_value=0), Mock()
        modules = patch.dict(sys.modules, {
            "backend.__main__": SimpleNamespace(check_database=self.database),
            "backend.app": SimpleNamespace(create_app=self.factory),
        })
        mocks = patch.multiple(installer, LIVE=self.live, DROP=self.drop,
                               subprocess=SimpleNamespace(check_output=self.directory),
                               system=self.system, switch_release=self.switch, validate_site=self.validate,
                               ready=self.ready, verify_served=self.verify)
        for item in (modules, mocks):
            item.start()
            self.addCleanup(item.stop)
        self.drop.write_text(installer.make_drop(self.ids), encoding="utf-8")

    def test_check_update_reviews_candidate_without_stopping_service(self):
        installer.update_pilot("check-update", self.candidate, self.ids, {})
        self.directory.assert_called_once_with(
            ["systemctl", "show", installer.UNIT, "-p", "WorkingDirectory", "--value"],
            text=True, timeout=10)
        self.system.assert_called_once_with("is-active", "--quiet", installer.UNIT)
        self.assertEqual(self.validate.call_args_list, [call(self.live), call(self.candidate)])
        self.ready.assert_called_once_with()
        self.verify.assert_called_once_with(self.live)
        self.database.assert_called_once_with({"PILOT_IDS": self.ids})
        self.factory.assert_called_once_with({"PILOT_IDS": self.ids})
        self.assertEqual(self.client.get.call_args_list, [
            call("/api/auth/options"), call("/api/products?page_size=1&view=card")])
        self.switch.assert_not_called()

    def test_other_working_directory_blocks_update(self):
        self.directory.return_value = str(self.candidate)
        with self.assertRaises(ValueError):
            installer.update_pilot("update", self.candidate, self.ids, {})
        self.system.assert_not_called()
        self.database.assert_not_called()
        self.switch.assert_not_called()

    def test_existing_auth_overrides_block_update(self):
        for name in ("zzz-campus-sysu.conf", "zzz-campus-mail.conf"):
            override = self.drop.with_name(name)
            override.touch()
            with self.subTest(name=name), self.assertRaises(ValueError):
                installer.update_pilot("update", self.candidate, self.ids, {})
            override.unlink()
        self.directory.assert_not_called()
        self.system.assert_not_called()
        self.database.assert_not_called()
        self.switch.assert_not_called()

    def test_candidate_with_changed_auth_policy_blocks_update(self):
        self.options["pilot"] = False
        with self.assertRaises(ValueError):
            installer.update_pilot("update", self.candidate, self.ids, {})
        self.system.assert_called_once_with("is-active", "--quiet", installer.UNIT)
        self.client.get.assert_called_once_with("/api/auth/options")
        self.switch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
