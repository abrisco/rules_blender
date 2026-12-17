"""Ensure `blender_launcher` opens files from the workspace."""

import os
import platform
import subprocess
import unittest
from pathlib import Path

from python.runfiles import Runfiles

# Run by Blender once the file has been opened.
_BLENDER_EXPR = """
import os

import bpy

workspace = os.path.realpath(os.environ["BUILD_WORKSPACE_DIRECTORY"])
filepath = os.path.realpath(bpy.data.filepath)
expected = os.path.join(workspace, *os.environ["EXPECTED_BLEND_FILE"].split("/"))
assert filepath == os.path.realpath(expected), (filepath, expected)

missing = [library.filepath for library in bpy.data.libraries if library.is_missing]
assert not missing, missing
assert "Crate" in bpy.data.objects, list(bpy.data.objects.keys())

assert "hello_ext_rename" in dir(bpy.ops.scene), "The extension is not enabled."

user = os.path.realpath(bpy.utils.resource_path("USER"))
assert user.startswith(os.path.realpath(os.environ["TEST_TMPDIR"])), user
"""


def rlocation(runfiles: Runfiles, rlocationpath: str) -> Path:
    """Look up a runfile and ensure the file exists

    Args:
        runfiles: The runfiles object
        rlocationpath: The runfile key

    Returns:
        The requested runifle.
    """
    # TODO: https://github.com/periareon/rules_venv/issues/37
    source_repo = None
    if platform.system() == "Windows":
        source_repo = ""
    runfile = runfiles.Rlocation(rlocationpath, source_repo)
    if not runfile:
        raise FileNotFoundError(f"Failed to find runfile: {rlocationpath}")
    path = Path(runfile)
    if not path.exists():
        raise FileNotFoundError(f"Runfile does not exist: ({rlocationpath}) {path}")
    return path


class LauncherTests(unittest.TestCase):
    """Test cases for `blender_launcher`."""

    def setUp(self) -> None:
        runfiles = Runfiles.Create()
        if not runfiles:
            raise EnvironmentError("Failed to locate runfiles.")

        self.launcher = rlocation(runfiles, os.environ["LAUNCHER"])
        blend_file = rlocation(runfiles, os.environ["BLEND_FILE"])

        # The runfiles of this test stand in for a workspace.
        short_path = os.environ["BLEND_FILE"].partition("/")[2]
        workspace = str(blend_file)[: -len(short_path)].rstrip("/\\")

        self.env = dict(os.environ)
        self.env.update(
            {
                "BUILD_WORKSPACE_DIRECTORY": workspace,
                "EXPECTED_BLEND_FILE": short_path,
                "RULES_BLENDER_LAUNCHER_CONFIG": os.environ["LAUNCHER_CONFIG"],
                "RULES_BLENDER_USER_DIR": str(Path(os.environ["TEST_TMPDIR"]) / "user"),
            }
        )

    def _launch(self, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                str(self.launcher),
                "--background",
                "--python-exit-code",
                "1",
                "--python-expr",
                _BLENDER_EXPR,
            ],
            env=env,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
        )

    def test_opens_workspace_file(self) -> None:
        """Test that the file in the workspace is opened with extensions enabled."""
        result = self._launch(self.env)
        self.assertEqual(0, result.returncode, result.stdout)

    def test_requires_bazel_run(self) -> None:
        """Test that the launcher fails when the workspace is unknown."""
        env = dict(self.env)
        del env["BUILD_WORKSPACE_DIRECTORY"]
        result = self._launch(env)
        self.assertNotEqual(0, result.returncode, result.stdout)
        self.assertIn("must be run with `bazel run`", result.stdout)


if __name__ == "__main__":
    unittest.main()
