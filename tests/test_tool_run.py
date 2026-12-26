import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tool_run import find_tool, tool  # noqa: E402


class ToolTest(unittest.TestCase):
    def test_stdout_and_stderr_both_land_in_the_log_after_the_command(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "tool.log"

            tool("/bin/sh")(["-c", "echo Copy complete.; echo Encode done! >&2"], log)

            lines = log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines[0].startswith("Command: /bin/sh -c"))
        self.assertIn("Copy complete.", lines)
        self.assertIn("Encode done!", lines)
        self.assertTrue(lines[-1].startswith("End: "))


class FindToolTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.on_path, self.install = root / "bin", root / "MakeMKV"
        self.on_path.mkdir()
        self.install.mkdir()
        self.enterContext(mock.patch.dict(os.environ, {"PATH": str(self.on_path)}))

    def program(self, folder, name):
        path = folder / name
        path.write_text("#!/bin/sh\n", encoding="utf-8")
        path.chmod(0o755)
        return str(path)

    def test_a_tool_on_path_is_found(self):
        makemkvcon = self.program(self.on_path, "makemkvcon")

        self.assertEqual(find_tool(["makemkvcon64", "makemkvcon"], [self.install]), makemkvcon)

    def test_the_first_name_on_path_wins(self):
        self.program(self.on_path, "makemkvcon")
        makemkvcon64 = self.program(self.on_path, "makemkvcon64")

        self.assertEqual(find_tool(["makemkvcon64", "makemkvcon"], [self.install]), makemkvcon64)

    def test_path_is_searched_before_the_install_folder(self):
        self.program(self.install, "makemkvcon64")
        makemkvcon = self.program(self.on_path, "makemkvcon")

        self.assertEqual(find_tool(["makemkvcon64", "makemkvcon"], [self.install]), makemkvcon)

    def test_a_tool_off_path_is_found_in_its_install_folder(self):
        makemkvcon64 = self.program(self.install, "makemkvcon64")

        self.assertEqual(find_tool(["makemkvcon64", "makemkvcon"], [self.install]), makemkvcon64)

    def test_a_missing_tool_is_none(self):
        self.assertIsNone(find_tool(["makemkvcon64", "makemkvcon"], [self.install]))


if __name__ == "__main__":
    unittest.main()
