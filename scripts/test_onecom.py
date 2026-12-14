"""Exercise deployment against a local filesystem and simulated HTTP responses."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import onecom as m


class Local:
    def chdir(self, path):
        assert path == m.ROOT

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
                                     PUBLIC_TURNSTILE_SITE_KEY="test"))
        Path("onecom-target.txt").write_bytes(b"a"*32)
        Path(".htaccess").write_bytes(b"WordPress rules")
        for name in ("index.php", "wp-admin/index.php", "wp-config.php", "dist/index.html",
                     "dist/en/index.html", "dist/404.html", "dist/data/events.json",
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
        if path == "/api/bokning":
            return 405, "POST", b""
        if path == "/onecom-target.txt":
            return 200, None, b"a"*32
        return 200, None, b"pulsanalys"

    def run_action(self, action="publish", target="wordpress"):
        os.environ.update(ACTION=action, TARGET=target)
        m.deploy(Local(), self.client)

    def test_empty_root(self):
        os.environ["ROOT"] = ""
        self.run_action("verify")
        del os.environ["ROOT"]
        self.run_action("verify")
        os.environ["ROOT"] = "/wrong"
        with self.assertRaisesRegex(ValueError, "Unexpected destination"):
            self.run_action("verify")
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
