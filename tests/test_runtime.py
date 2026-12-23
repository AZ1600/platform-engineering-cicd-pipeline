import unittest
from pathlib import Path

from scripts.check_runtime import check_runtime

STATUS = """Name: nginx
Uid: 101 101 101 101
Gid: 101 101 101 101
CapEff: 0000000000000000
CapPrm: 0000000000000000
CapBnd: 0000000000000000
NoNewPrivs: 1
"""
MOUNTS = """42 21 0:12 / / ro,relatime - overlay overlay rw
43 42 0:13 / /tmp rw,nosuid,noexec,relatime shared:9 - tmpfs tmpfs rw
"""


class RuntimeTests(unittest.TestCase):
    def test_expected_runtime(self):
        check_runtime(STATUS, MOUNTS)

    def test_wrong_user_or_group(self):
        for field in ("Uid", "Gid"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                check_runtime(STATUS.replace(field + ": 101", field + ": 0"), MOUNTS)

    def test_privilege_flag_disabled_or_missing(self):
        for replacement in ("NoNewPrivs: 0", ""):
            with self.subTest(value=replacement), self.assertRaisesRegex(ValueError, "NoNewPrivs"):
                check_runtime(STATUS.replace("NoNewPrivs: 1", replacement), MOUNTS)

    def test_capabilities_present_or_missing(self):
        for key in ("CapEff", "CapPrm", "CapBnd"):
            for change in (key + ": 1", "Unknown: 0"):
                with self.subTest(key=key, change=change), self.assertRaisesRegex(ValueError, key):
                    check_runtime(STATUS.replace(key + ": " + "0" * 16, change), MOUNTS)

    def test_writable_root(self):
        with self.assertRaisesRegex(ValueError, "root"):
            check_runtime(STATUS, MOUNTS.replace("ro,relatime", "rw,relatime"))

    def test_bad_tmp_mount(self):
        for value in ("/tmp", "nosuid", "noexec", "rw,", "tmpfs"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "/tmp"):
                check_runtime(STATUS, MOUNTS.replace(value, "other"))

    def test_incomplete_evidence(self):
        for data in ("", "bad record", MOUNTS + MOUNTS):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check_runtime(STATUS, data)

    def test_workflow_order(self):
        path = Path(__file__).resolve().parents[1] / ".github/workflows/validate-container.yml"
        workflow = path.read_text(encoding="utf-8")
        check = workflow.index("run: python3 scripts/check_runtime.py")
        self.assertLess(workflow.index("- name: Verify application response"), check)
        self.assertLess(check, workflow.index("- name: Remove test container"))
