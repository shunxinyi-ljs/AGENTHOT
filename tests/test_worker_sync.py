"""Run the Worker validation tests under the Python unittest suite."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WorkerSyncTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is not available")
    def test_worker_sync_suite(self):
        proc = subprocess.run(
            ["node", "--test", str(ROOT / "tests" / "worker_sync.test.mjs")],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, msg=f"{proc.stdout}\n{proc.stderr}")


if __name__ == "__main__":
    unittest.main()
