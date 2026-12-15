import unittest
from unittest.mock import Mock, patch
from pathlib import PurePosixPath
import preview as p


class Preview(unittest.TestCase):
    def test_isolation(self):
        s = Mock()
        s.normalize.return_value = p.m.ROOT
        with self.assertRaises(ValueError):
            p.select_root(s)
        s.normalize.return_value = str(PurePosixPath(p.m.ROOT).parent / "90d6938d")
        s.lstat.side_effect = FileNotFoundError
        p.select_root(s)

    @patch("onecom.write")
    @patch("onecom.get", return_value=(200, None, b"wrong"))
    def test_wrong_domain(self, get, write):
        s = Mock()
        with self.assertRaises(ValueError):
            p.verify_domain(s)
        s.remove.assert_called_once_with(write.call_args.args[1])

    @patch("onecom.get")
    def test_read_only(self, get):
        page = (200, None, b"<!--pa-release:preview-1-1-->")
        responses = [page, page, (200, None, b'[{"slug":"event-537"}]'),
                     (200, None, b'<form data-preview="yes">')]
        get.side_effect = responses + [(405, "GET, HEAD", b"")]
        p.verify_pages("preview-1-1")
        get.side_effect = responses + [(405, "POST", b"")]
        with self.assertRaises(RuntimeError):
            p.verify_pages("preview-1-1")
