#!/usr/bin/env python3
"""Run the tests from the pinned Wakaama multi-chip implementation."""
from pathlib import Path
import runpy
ROOT = Path(__file__).resolve().parents[2]
runpy.run_path(str(ROOT / 'Custom/Common/Lib/wakaama/examples/device/tests/test_port.py'),
              run_name='__main__')
