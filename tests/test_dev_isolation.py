"""Keep development launches separate from the installed application."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main
from bilinotify.core import paths, scheduler


class DevelopmentIsolation(unittest.TestCase):
    def test_source_root(self):
        self.assertEqual(paths.app_data_dir(), Path(main.__file__).resolve().parent)

    def test_reject_override(self):
        with self.assertRaises(SystemExit) as result, patch("sys.stderr"):
            main.main(["--data-dir", "other"])
        self.assertEqual(result.exception.code, 2)

    def test_unwritable(self):
        with patch.object(tempfile, "NamedTemporaryFile", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                paths.app_data_dir()

    def test_portable(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(paths.sys, "frozen", True, create=True):
            root = Path(tmp).resolve()
            other = root / "other"
            with patch.dict(os.environ, BILILIVE_NOTIFY_DATA=str(other)), patch.object(
                paths.sys, "executable", str(root / "demo.exe")
            ):
                self.assertEqual(paths.app_data_dir(), root)
                self.assertEqual(Path(paths.temp_dir()), root / "tmp")
                store = main.Store()
                store.save_config()
                store.config["onboarding_done"] = True
                store.save_config()
                self.assertTrue(main.Store().config["onboarding_done"])
                self.assertTrue((root / "config.json.bak").exists())
                self.assertFalse(other.exists())

    def test_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            for value in ("{", "null", "[]"):
                path.write_text(value)
                with self.assertRaises(ValueError):
                    main.Store(tmp)
                self.assertEqual(path.read_text(), value)

    def test_separate_run_key(self):
        self.assertTrue(scheduler.RUN_NAME.startswith("Umiki-Fairy-Dev-"))
        self.assertNotEqual(scheduler.run_name("甲/main.py"), scheduler.run_name("乙/main.py"))
