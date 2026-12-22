"""Run offline phone-harness checks without installing robot dependencies."""

import argparse
from pathlib import Path
import sys
import unittest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--full",
        action="store_true",
        help="Include motion/kinematics tests; requires the harness control dependencies",
    )
    args = parser.parse_args()
    component = Path(__file__).resolve().parents[1] / "devices/pi/phone-teleop"
    sys.path.insert(0, str(component / "harness"))
    sys.path.insert(0, str(component / "tests"))
    loader = unittest.TestLoader()
    if args.full:
        suite = loader.discover(str(component / "tests"))
    else:
        # These modules use only the standard library, fake loopback receivers,
        # temporary files and fake controller processes. No HEBI/serial imports.
        suite = loader.loadTestsFromNames(
            ["test_config", "test_dual_dashboard", "test_session_reset"]
        )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
