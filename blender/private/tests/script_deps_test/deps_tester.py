"""Ensure scripts are able to import their dependencies within Blender."""

import os
import sys
import unittest

import bpy

from blender.private.tests.script_deps_test import describe, sibling


class ScriptDepsTests(unittest.TestCase):
    """Test cases for the environment scripts run in."""

    def test_dependency(self) -> None:
        """Test that `deps` of the script can be imported."""
        self.assertEqual(
            ["Camera", "Cube", "Light"], describe.sorted_names(bpy.data.objects)
        )

    def test_sibling_module(self) -> None:
        """Test that other sources of the script can be imported."""
        self.assertEqual("Hello from a sibling module", sibling.GREETING)

    def test_python_version(self) -> None:
        """Test that the toolchain knows what interpreter Blender bundles."""
        self.assertEqual(
            f"{sys.version_info.major}.{sys.version_info.minor}",
            os.environ["RULES_BLENDER_PYTHON_VERSION"],
        )


if __name__ == "__main__":
    unittest.main(argv=[__file__])
