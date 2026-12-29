"""Shared test selection for direct unittest discovery and the local gate."""

import os
import shutil
import unittest

requires_node = unittest.skipUnless(
    os.environ.get("MFGBENCH_TEST_PYTHON_ONLY") != "1" and shutil.which("node") is not None,
    "independent check requires Node and the full test mode",
)
