import copy
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import phone_profiles as profiles


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.original = copy.deepcopy(profiles.PROFILES)
        self.state, self.model = profiles.STATE_ROOT, profiles.MODEL_PATH
        self.example = (profiles.ROOT / "config.example.toml").read_text()

    def tearDown(self):
        profiles.PROFILES.clear()
        profiles.PROFILES.update(self.original)
        profiles.STATE_ROOT, profiles.MODEL_PATH = self.state, self.model

    def load(self, text):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text(text)
            profiles.load_config(p)
            return Path(d).resolve()

    def test_paths_resolve_relative_to_config_not_current_directory(self):
        base = self.load(self.example)
        self.assertEqual(
            profiles.profile("follower_1")["directory"], base / ".state/follower_1"
        )
        self.assertEqual(
            profiles.profile("follower_2")["calibration"],
            base / "calibration/follower_2.json",
        )

    def test_duplicate_ports_phones_boards_and_calibration_are_rejected(self):
        for old, new in [
            ("8766", "8765"),
            ("mobileIO-follower1", "mobileIO"),
            ("REPLACE_WITH_FIRST_ARM_ADAPTER", "REPLACE_WITH_SECOND_ARM_ADAPTER"),
            ("calibration/follower_1.json", "calibration/follower_2.json"),
        ]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                self.load(self.example.replace(old, new))
            self.assertEqual(profiles.PROFILES, self.original)

    def test_serial_aliases_cannot_assign_one_board_to_two_arms(self):
        with tempfile.TemporaryDirectory() as d:
            a = Path(d) / "a"
            b = Path(d) / "b"
            a.touch()
            b.symlink_to(a)
            text = self.example.replace(
                "/dev/serial/by-id/REPLACE_WITH_FIRST_ARM_ADAPTER", str(a)
            ).replace("/dev/serial/by-id/REPLACE_WITH_SECOND_ARM_ADAPTER", str(b))
            with self.assertRaises(ValueError):
                self.load(text)

    def assert_invalid(self, text, field):
        with self.assertRaisesRegex(ValueError, re.escape(field)):
            self.load(text)
        self.assertEqual(profiles.PROFILES, self.original)
        self.assertEqual(profiles.STATE_ROOT, self.state)
        self.assertEqual(profiles.MODEL_PATH, self.model)

    def test_missing_fields_name_the_arm_and_setting(self):
        for field in ("family", "name", "dashboard_port", "serial_port", "calibration"):
            line = next(
                line for line in self.example.splitlines()
                if line.startswith(field + " =")
            )
            with self.subTest(field=field):
                self.assert_invalid(
                    self.example.replace(line + "\n", "", 1), f"arms.follower_1.{field}"
                )
        self.assert_invalid('state_dir = ".state"\n', "arms")

    def test_unknown_settings_are_not_silently_ignored(self):
        for old, new, field in (
            ("state_dir =", "state_dr =", "state_dr"),
            ("dashboard_port =", "dashboard_prt =", "arms.follower_1.dashboard_prt"),
        ):
            with self.subTest(field=field):
                self.assert_invalid(self.example.replace(old, new, 1), field)

    def test_invalid_tables_and_field_types_have_actionable_errors(self):
        self.assert_invalid("arms = []\n", "arms")
        self.assert_invalid("[arms]\nfollower_1 = 1\nfollower_2 = {}\n", "arms.follower_1")
        for old, new, field in (
            ('state_dir = ".state"', 'state_dir = ""', "state_dir"),
            (
                'urdf = "models/SO101/so101_new_calib.urdf"',
                "urdf = true", "urdf",
            ),
            (
                'calibration = "calibration/follower_1.json"',
                "calibration = 12", "arms.follower_1.calibration",
            ),
            (
                'calibration = "calibration/follower_1.json"',
                'calibration = " "', "arms.follower_1.calibration",
            ),
            ('family = "HEBI"', 'family = ""', "arms.follower_1.family"),
            (
                "dashboard_port = 8766", "dashboard_port = true",
                "arms.follower_1.dashboard_port",
            ),
            (
                'serial_port = "/dev/serial/by-id/REPLACE_WITH_FIRST_ARM_ADAPTER"',
                'serial_port = "relative-tty"', "arms.follower_1.serial_port",
            ),
        ):
            with self.subTest(field=field, new=new):
                self.assert_invalid(self.example.replace(old, new, 1), field)

    def test_optional_paths_still_use_config_directory_defaults(self):
        text = "\n".join(
            line for line in self.example.splitlines()
            if not line.startswith(("state_dir =", "urdf ="))
        )
        base = self.load(text)
        self.assertEqual(profiles.STATE_ROOT, base / ".state")
        self.assertEqual(profiles.MODEL_PATH, base / "models/SO101/so101_new_calib.urdf")

    def test_dashboard_reports_config_errors_before_starting(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "broken.toml"
            for content, expected in (
                ('[arms]\n', "Configure exactly follower_1 and follower_2"),
                ('[arms', "Invalid"),
                (None, "No such file"),
            ):
                with self.subTest(content=content):
                    if content is None:
                        path.unlink()
                    else:
                        path.write_text(content)
                    result = subprocess.run(
                        [
                            sys.executable,
                            str(profiles.ROOT / "harness/dual_dashboard.py"),
                            "--config", str(path),
                        ],
                        capture_output=True, text=True, timeout=5,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(expected, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertFalse((Path(d) / ".state").exists())


if __name__ == "__main__":
    unittest.main()
