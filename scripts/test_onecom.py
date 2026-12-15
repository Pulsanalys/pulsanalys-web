"""Exercise deployment against a local filesystem and simulated HTTP responses."""
import os
from contextlib import nullcontext
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import onecom as m


class ConnectionTests(unittest.TestCase):
    @patch("onecom.time.sleep")
    @patch("onecom.socket.create_connection")
    def test_timeout_then_success(self, connect, sleep):
        sock = Mock()
        connect.side_effect = [TimeoutError(), sock]
        self.assertIs(m.connect_tcp("example.test"), sock)
        self.assertEqual(connect.call_count, 2)
        connect.assert_called_with(("example.test", 22), timeout=20)
        sleep.assert_called_once_with(5)

    @patch("onecom.time.sleep")
    @patch("onecom.socket.create_connection", side_effect=TimeoutError)
    def test_bounded_timeout(self, connect, sleep):
        with self.assertRaisesRegex(TimeoutError, "3 attempts"):
            m.connect_tcp("example.test")
        self.assertEqual(connect.call_count, 3)
        self.assertEqual([x.args[0] for x in sleep.call_args_list], [5, 10])

    @patch("onecom.socket.create_connection", side_effect=ConnectionRefusedError)
    def test_no_retry_other_errors(self, connect):
        with self.assertRaises(ConnectionRefusedError):
            m.connect_tcp("example.test")
        connect.assert_called_once()


class Local:
    def chdir(self, path):
        assert path == m.ROOT

    close = Mock()
    rename = staticmethod(os.rename)
    stat = staticmethod(os.stat)
    normalize = staticmethod(os.path.realpath)
    lstat = staticmethod(os.lstat)
    mkdir = staticmethod(os.mkdir)
    chmod = staticmethod(os.chmod)
    put = staticmethod(shutil.copyfile)
    posix_rename = staticmethod(os.replace)
    remove = staticmethod(os.remove)
    rmdir = staticmethod(os.rmdir)
    listdir = staticmethod(os.listdir)
    listdir_attr = staticmethod(lambda p: [Mock(filename=n, st_mode=os.lstat(Path(p)/n).st_mode)
                                           for n in os.listdir(p)])

    def open(self, path, mode):
        return open(path, "xb" if mode == "wx" else mode)


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        root = Path("www").resolve()
        root.mkdir()
        os.chdir(root)
        self.enterContext(patch.multiple(m, ROOT=str(root), PRIVATE=str(root.parent / "private")))
        self.enterContext(patch.dict(os.environ, ROOT=str(root), SITE_URL=m.URL, ACTION="publish",
                                     APPROVED_URL=m.URL, PUBLIC_STAGING="false",
                                     GITHUB_RUN_ID="1", GITHUB_RUN_ATTEMPT="1",
                                     DB_NAME="example", DB_USER="user", DB_PASSWORD="private-password",
                                     PUBLIC_TURNSTILE_SITE_KEY="test", TURNSTILE_SECRET_KEY="test-private-key"))
        Path("onecom-target.txt").write_bytes(b"a"*32)
        Path(".htaccess").write_bytes(b"WordPress rules")
        for name in ("index.php", "wp-admin/index.php", "wp-config.php", "dist/index.html", "dist/booking-fields.json",
                     "dist/en/index.html", "dist/404.html", "dist/data/events.json",
                     "dist/utbildningar-och-forelasningar/pa-event-template/index.html",
                     "dist/utbildningar-och-forelasningar/index.html"):
            p = Path(name)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"pulsanalys")
        self.get = self.enterContext(patch.object(m, "get", side_effect=self.http))
        self.backup = self.enterContext(patch.object(m, "backup", wraps=m.backup))
        self.client = Mock()
        self.client.exec_command.return_value = (None, Mock(), None)
        self.client.exec_command.return_value[1].channel.recv_exit_status.return_value = 0

    def http(self, path):
        if path == "/data/events.json":
            return 200, None, b"[]"
        if path == "/api/bokning":
            return 405, "POST", b""
        if path == "/onecom-target.txt":
            return 200, None, b"a"*32
        return 200, None, b"pulsanalys"

    def run_action(self, action="publish", target="wordpress"):
        os.environ.update(ACTION=action, TARGET=target)
        def connect():
            return nullcontext((Local(), self.client))

        def simulate(client, version):
            original_backup(client, version)
            dest = Path(m.PRIVATE) / ("backup-" + version)
            dest.mkdir()
            for name in ("wordpress.tar.gz", "mysql.sql.gz", "complete"):
                (dest / name).write_bytes(b"fixture")

        original_backup = self.backup
        with patch.object(m, "session", side_effect=connect) as sessions, patch.object(m, "backup", side_effect=simulate):
            m.deploy()
            self.assertEqual(sessions.call_count, 2 if action in ("publish", "backup") else 1)

    def test_partial_baseline(self):
        folder = Path(m.PRIVATE)
        folder.mkdir()
        (folder / "baseline").touch()
        self.run_action("backup")
        self.assertEqual((folder / "baseline").read_bytes(), b"1-1")
        self.assertEqual(len(list(folder.glob("baseline.orphan-*"))), 1)
        self.run_action("rollback")

    def test_reconnect_checks_marker(self):
        self.backup.side_effect = lambda *_: Path("onecom-target.txt").write_bytes(b"b"*32)
        with self.assertRaisesRegex(ValueError, "Destination changed"):
            self.run_action("backup")
        self.assertFalse((Path(m.PRIVATE)/"original").exists())

    def test_reconnect_checks_archives(self):
        with patch.object(Local, "stat", return_value=Mock(st_size=0)):
            with self.assertRaisesRegex(RuntimeError, "incomplete backup"):
                self.run_action("backup")
        self.assertFalse((Path(m.PRIVATE)/"baseline").exists())

    def test_empty_root(self):
        os.environ["ROOT"] = ""
        self.run_action("verify")
        del os.environ["ROOT"]
        self.run_action("verify")
        os.environ["ROOT"] = "/wrong"
        with self.assertRaisesRegex(ValueError, "Unexpected destination"):
            self.run_action("verify")
        self.backup.assert_not_called()

    def test_dynamic_home(self):
        Path("dist/index.html").write_bytes(b"__PA_list_sv_all__")
        self.get.side_effect = lambda path: (200, None, b"page<!--pa-release:1-1-->") if path == "/" else self.http(path)
        self.run_action()
        self.assertIn("^(?:index[.]html)?$", Path(m.RULES).read_text())

    def test_booking_release(self):
        self.run_action()
        base = Path(m.PUBLIC)/"1-1"
        private = m.json.loads((Path(m.PRIVATE)/"turnstile-1-1").read_text())
        self.assertEqual(private["turnstile"], "test-private-key")
        self.assertEqual(private["password"], "private-password")
        self.assertTrue((base/"events.php").is_file())
        handler = (base/"booking.php").read_text()
        self.assertNotIn("test-private-key", handler)
        self.assertNotIn("__PRIVATE_KEY_PATH__", handler)
        config = Path(m.RULES).read_text()
        self.assertIn("api/bokning", config)
        self.assertIn("pa-releases/1-1/booking.php", config)
        self.assertIn("/blogg/$3/", config)
        self.assertIn("Content-Security-Policy", config)

    def test_php_unavailable_restores_wordpress(self):
        self.get.side_effect = lambda path: (503, None, b"") if path == "/api/bokning" else self.http(path)
        with self.assertRaisesRegex(RuntimeError, "Booking route"):
            self.run_action()
        self.assertEqual(Path(m.RULES).read_bytes(), b"WordPress rules")
        self.assertFalse((Path(m.PRIVATE)/"ok-1-1").exists())

    def test_missing_secret(self):
        del os.environ["TURNSTILE_SECRET_KEY"]
        with self.assertRaisesRegex(ValueError, "TURNSTILE_SECRET_KEY"):
            self.run_action()
        self.backup.assert_not_called()

    def test_initial_backup(self):
        del os.environ["PUBLIC_TURNSTILE_SITE_KEY"]
        with patch.object(m, "switch") as switch:
            self.run_action("backup")
            self.backup.assert_called_once()
            self.assertFalse(Path(m.PUBLIC).exists())
            self.run_action("rollback")
            switch.assert_not_called()
        self.assertEqual(Path(m.RULES).read_bytes(), b"WordPress rules")

    def test_failed_initial_backup(self):
        self.backup.side_effect = RuntimeError("export failed")
        with self.assertRaises(RuntimeError):
            self.run_action("backup")
        self.assertFalse((Path(m.PRIVATE)/"original").exists())
        with self.assertRaisesRegex(ValueError, "Missing WordPress"):
            self.run_action("rollback")

    def test_verify(self):
        self.run_action("verify")
        self.backup.assert_not_called()
        self.assertFalse(Path(m.PRIVATE).exists())

    def test_backup_failure(self):
        self.client.exec_command.return_value[1].channel.recv_exit_status.return_value = 1
        with self.assertRaises(RuntimeError):
            self.run_action()
        self.assertFalse(Path(m.PUBLIC).exists())
        self.assertEqual(Path(m.RULES).read_bytes(), b"WordPress rules")

    def test_automatic(self):
        self.run_action()
        os.environ["GITHUB_RUN_ID"] = "2"
        Path("dist/index.html").write_bytes(b"wrong")
        with self.assertRaises(RuntimeError):
            self.run_action()
        self.assertEqual(Path(m.RULES).read_bytes(), m.rules("1-1"))

    def test_no_original_rules(self):
        Path(m.RULES).unlink()
        self.run_action()
        self.run_action("rollback")
        self.assertFalse(Path(m.RULES).exists())

    def test_retention_and_manual(self):
        for i in range(1, 7):
            os.environ["GITHUB_RUN_ID"] = str(i)
            self.run_action()
        self.assertEqual(len(os.listdir(m.PUBLIC)), 5)
        with self.assertRaises(ValueError):
            self.run_action("rollback", "1-1")
        self.run_action("rollback", "2-1")
        self.assertEqual(Path(m.RULES).read_bytes(), m.rules("2-1"))
        self.run_action("rollback")
        self.assertEqual(Path(m.RULES).read_bytes(), b"WordPress rules")

    def test_backup_diagnostics(self):
        for status, phrase in [(37, "pulsanalys.cnf"), (38, "ONECOM_DB_NAME"),
                               (40, "tar creation"), (42, "WP-CLI"), (43, "mysqldump"),
                               (47, "verification"), (-1, "SSH")]:
            self.client.exec_command.return_value[1].channel.recv_exit_status.return_value = status
            with self.assertRaisesRegex(RuntimeError, phrase):
                m.backup(self.client, "1-1")

    def test_mysql_preflight(self):
        tools = Path("../tools").resolve()
        tools.mkdir()
        for name in ("tar", "gzip", "grep", "mysqldump"):
            (tools/name).symlink_to("/bin/true")
        home = tools.parent
        with patch.dict(os.environ, DB_NAME=""):
            m.backup(self.client, "1-1")
        cmd = self.client.exec_command.call_args.args[0]
        for code in (37, 38):
            result = subprocess.run(["/bin/sh", "-c", cmd], capture_output=True,
                                    env={"HOME": str(home), "PATH": str(tools)})
            self.assertEqual(result.returncode, code)
            self.assertEqual(result.stdout + result.stderr, b"")
            self.assertFalse(Path(m.PRIVATE).exists())
            (home / ".pulsanalys.cnf").touch()

    def test_retry_changed_file(self):
        real_tar = shutil.which("tar")
        fake = Path("../tar")
        fake.write_text(f"""#!/bin/sh
if ! test -f ../changed; then
    touch ../changed
    echo 'file changed as we read it' >&2
    exit 1
fi
exec {real_tar} "$@"
""")
        fake.chmod(0o700)
        self.test_archive()
        self.assertTrue(Path("../changed").exists())

    def test_db_failure_private(self):
        wp = Path("../wp").resolve()
        wp.write_text("#!/bin/sh\necho 'access denied' >&2\ntouch \"$5\"\nexit 1\n")
        wp.chmod(0o700)
        os.mkdir(m.PRIVATE)
        m.backup(self.client, "1-1")
        cmd = self.client.exec_command.call_args.args[0]
        with patch.dict(os.environ, PATH=str(wp.parent) + ":" + os.environ["PATH"]):
            result = subprocess.run(["/bin/sh", "-c", cmd], capture_output=True)
        self.assertEqual(result.returncode, 51)
        self.assertEqual(result.stderr + result.stdout, b"")
        self.assertEqual(os.listdir(m.PRIVATE), [])

    def test_tcp_export(self):
        with patch.dict(os.environ, DB_HOST_OVERRIDE="db.example.test"):
            m.backup(self.client, "1-1")
        cmd = self.client.exec_command.call_args.args[0]
        self.assertIn("--host=db.example.test --protocol=TCP --default-character-set=utf8mb4", cmd)
        with patch.dict(os.environ, DB_HOST_OVERRIDE="invalid host"):
            with self.assertRaises(ValueError):
                m.backup(self.client, "1-1")

    def test_wp_export_options(self):
        m.backup(self.client, "1-1")
        cmd = self.client.exec_command.call_args.args[0]
        self.assertIn('db export "$dest/mysql.sql" --single-transaction --quick "$@" 2>', cmd)
        self.assertNotIn('set -- "$@" --no-tablespaces', cmd)

    def test_cache_scope(self):
        excluded = "wp-content/cache/asset-cleanup/_storage/item/optimized.txt"
        retained = ["wp-content/uploads/photo.jpg", "wp-content/cache/other/data",
                    "wp-content/plugins/asset-cleanup/plugin.php", "wp-config.php"]
        for name in [excluded, *retained]:
            path = Path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.test_archive()
        archive = Path(m.PRIVATE)/"backup-1-1/wordpress.tar.gz"
        names = subprocess.check_output(["tar", "-tzf", archive], text=True).splitlines()
        self.assertNotIn("./" + excluded, names)
        for name in retained:
            self.assertIn("./" + name, names)

    def test_archive(self):
        script = Path("../wp").resolve()
        script.write_text("""#!/bin/sh
echo 'CREATE TABLE wp_options
CREATE TABLE wp_posts' > "$5"
""")
        script.chmod(0o700)
        os.environ["PATH"] = str(script.parent) + ":" + os.environ["PATH"]
        os.mkdir(m.PRIVATE)
        m.backup(self.client, "1-1")
        cmd = self.client.exec_command.call_args.args[0]
        subprocess.run(["bash", "-c", cmd], check=True)
        dest = Path(m.PRIVATE)/"backup-1-1"
        self.assertTrue((dest/"complete").exists())
        self.assertIn(b"./.htaccess", subprocess.check_output(["tar","-tzf",dest/"wordpress.tar.gz"]))
        self.assertTrue((dest/"mysql.sql.gz").exists())
