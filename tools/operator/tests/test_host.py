"""Exercise the host screen offline against mock proc and cgroup files."""
import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "classic_check", Path(__file__).resolve().parents[1] / "classic-check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)
GIB = check.GIB


class HostTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.write("proc/cpuinfo", "flags : fpu avx2\n" * 8)
        self.write("proc/self/cgroup", "0::/parent/leaf\n")
        self.write("sys/fs/cgroup/cgroup.controllers", "cpu memory\n")
        self.limits("parent/leaf")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def limits(self, group, cpu="max 100000", memory="max"):
        self.write(f"sys/fs/cgroup/{group}/cpu.max", cpu + "\n")
        self.write(f"sys/fs/cgroup/{group}/memory.max", memory + "\n")

    def screen(self, *, usable=8, installed=8, error=None):
        """Run on a mock server with 32 GiB of memory and return its output."""
        output = io.StringIO()
        pages = {"SC_PHYS_PAGES": 32 * GIB // 4096, "SC_PAGE_SIZE": 4096}
        with patch.object(check, "Path", lambda name: self.root / name.lstrip("/")), \
                patch.object(check.platform, "system", return_value="Linux"), \
                patch.object(check.platform, "machine", return_value="x86_64"), \
                patch.object(check.os, "sched_getaffinity", return_value=set(range(usable)), create=True), \
                patch.object(check.os, "cpu_count", return_value=installed), \
                patch.object(check.os, "sysconf", side_effect=pages.__getitem__), \
                patch.object(check.os, "geteuid", return_value=1000), \
                patch.object(check.resource, "getrlimit", return_value=(1024, 1000000)), \
                patch.object(check.shutil, "disk_usage", return_value=SimpleNamespace(free=100 * GIB)), \
                redirect_stdout(output):
            if error:
                with self.assertRaisesRegex(ValueError, error):
                    check.host(self.root)
            else:
                check.host(self.root)
        text = output.getvalue()
        for private in (str(self.root), "parent", "leaf", "/sys", "/proc"):
            self.assertNotIn(private, text)
        return text.splitlines()

    def test_unlimited_groups_report_the_host(self):
        self.limits("parent")
        self.assertEqual(self.screen()[:2], [
            "CPU 8 | RAM 32 GiB | free 100 GiB | files 1024/1000000",
            "CPU limit: host | RAM limit: host"])

    def test_unlimited_leaf_below_a_limited_parent(self):
        self.limits("parent", "200000 100000", str(8 * GIB))
        lines = self.screen(error="Review the failed checks")
        self.assertTrue(lines[0].startswith("CPU 2 | RAM 8 GiB |"))
        self.assertEqual(lines[1], "CPU limit: cgroup v2 | RAM limit: cgroup v2")
        self.assertIn("FAIL 4 logical CPUs for rehearsal", lines)
        self.assertIn("FAIL 16 GiB RAM for rehearsal", lines)

    def test_each_resource_has_its_own_source(self):
        self.limits("parent", "450000 100000")
        lines = self.screen()
        self.assertTrue(lines[0].startswith("CPU 4.5 | RAM 32 GiB |"))
        self.assertEqual(lines[1], "CPU limit: cgroup v2 | RAM limit: host")
        self.limits("parent", memory=str(16 * GIB))
        self.assertEqual(self.screen()[1], "CPU limit: host | RAM limit: cgroup v2")

    def test_a_quota_at_or_above_capacity_is_not_the_limit(self):
        for cpu, memory in (("800000 100000", 32 * GIB), ("1600000 100000", 64 * GIB)):
            with self.subTest(cpu=cpu):
                self.limits("parent", cpu, str(memory))
                self.assertEqual(self.screen()[1], "CPU limit: host | RAM limit: host")

    def test_restricted_affinity_is_not_blamed_on_the_host(self):
        self.assertEqual(self.screen(usable=4)[1], "CPU limit: CPU affinity | RAM limit: host")
        self.limits("parent", "200000 100000")
        self.assertEqual(self.screen(usable=4, error="failed checks")[1],
                         "CPU limit: cgroup v2 | RAM limit: host")


if __name__ == "__main__":
    unittest.main()
