"""Offline validation of synthetic containers. Never opens USB devices."""
from pathlib import Path
import sys
import unittest

folder = Path(__file__).resolve().parent / "tools/nikon-fw-key-tool"
if __name__ == "__main__":
    import os
    os.chdir(folder)
    sys.path.insert(0, str(folder))
    suite = unittest.defaultTestLoader.discover("tests", pattern="test_validation.py")
    count = suite.countTestCases()
    if count < 18:
        raise SystemExit(f"Expected at least 18 validation tests, found {count}")
    report = unittest.TextTestRunner().run(suite)
    if not report.wasSuccessful() or report.skipped:
        raise SystemExit(1)
    print("CONTAINER-PASS", count, "tests")
