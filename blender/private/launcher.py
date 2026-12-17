"""Open Blender, optionally on a `.blend` file in the current workspace."""

import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

from python.runfiles import Runfiles

from blender.private.extension_utils import (
    install_extensions,
    parse_version,
    require_extension_support,
    supports_offline_mode,
)

RULES_BLENDER_LAUNCHER_CONFIG = "RULES_BLENDER_LAUNCHER_CONFIG"
RULES_BLENDER_USER_DIR = "RULES_BLENDER_USER_DIR"

# What a file tracked by Git LFS starts with when its content has not been
# downloaded.
LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/"


def _rlocation(runfiles: Runfiles, rlocationpath: str) -> Path:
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


def cache_dir() -> Path:
    """Locate the directory for files that should outlive the current process.

    Returns:
        The cache directory of the current user.
    """
    system = platform.system()
    if system == "Windows" and os.getenv("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"])
    if system == "Darwin":
        return Path.home() / "Library" / "Caches"
    if os.getenv("XDG_CACHE_HOME"):
        return Path(os.environ["XDG_CACHE_HOME"])
    return Path.home() / ".cache"


def user_dir(workspace_dir: Path) -> Path:
    """Determine where Blender should keep preferences and other user data.

    Blender is never pointed at the directory a host install of Blender would
    use so that it always behaves the same way for everyone in a workspace.
    Each workspace is given a directory of its own which is reused between
    launches so that changes to preferences are kept.

    Args:
        workspace_dir: The root of the current workspace.

    Returns:
        The directory.
    """
    if os.getenv(RULES_BLENDER_USER_DIR):
        return Path(os.path.abspath(os.environ[RULES_BLENDER_USER_DIR]))

    digest = hashlib.sha256(str(workspace_dir).encode("utf-8")).hexdigest()[:16]
    return cache_dir() / "rules_blender" / "launcher" / digest


def blender_environ(user: Path) -> dict[str, str]:
    """Create the environment to run Blender in.

    Args:
        user: The directory for user data. See `user_dir`.

    Returns:
        Environment variables for the Blender process.
    """
    # Blender bundles it's own Python so nothing about the interpreter running
    # this script should be allowed to leak into it. Nothing should be read
    # from the runfiles of this script either.
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("PYTHON", "RUNFILES_", "RULES_VENV_"))
    }
    env["PYTHONNOUSERSITE"] = "1"

    env["BLENDER_USER_RESOURCES"] = str(user)
    for name in ("config", "datafiles", "extensions", "scripts"):
        env[f"BLENDER_USER_{name.upper()}"] = str(user / name)

    return env


def locate_blend_file(workspace_dir: Path, short_path: str) -> Path:
    """Locate a `.blend` file in the workspace.

    Args:
        workspace_dir: The root of the current workspace.
        short_path: The path of the file relative to the workspace.

    Returns:
        The path of the file to open.
    """
    blend_file = workspace_dir / short_path
    if not blend_file.is_file():
        raise FileNotFoundError(f"`{short_path}` does not exist in {workspace_dir}")

    with blend_file.open("rb") as stream:
        if stream.read(len(LFS_POINTER_PREFIX)) == LFS_POINTER_PREFIX:
            raise ValueError(
                f"`{short_path}` is a Git LFS pointer. Run `git lfs pull` to"
                " download the file."
            )

    return blend_file


def main() -> None:
    """The main entrypoint."""
    # Files are opened where they're checked in so that saving a file in
    # Blender changes the workspace and not a copy of it.
    workspace = os.getenv("BUILD_WORKSPACE_DIRECTORY")
    if not workspace or RULES_BLENDER_LAUNCHER_CONFIG not in os.environ:
        print(
            "ERROR: The current workspace could not be found. This target must"
            " be run with `bazel run`.",
            file=sys.stderr,
        )
        sys.exit(1)
    workspace_dir = Path(workspace)

    runfiles = Runfiles.Create()
    if not runfiles:
        raise EnvironmentError("Failed to locate runfiles")

    config = json.loads(
        _rlocation(runfiles, os.environ[RULES_BLENDER_LAUNCHER_CONFIG]).read_text(
            encoding="utf-8"
        )
    )

    blender = _rlocation(runfiles, config["blender"])
    user = user_dir(workspace_dir)
    user.mkdir(parents=True, exist_ok=True)
    env = blender_environ(user)

    command = [str(blender)]
    try:
        version = parse_version(config["blender_version"])
        if config["blend_file"]:
            command.append(str(locate_blend_file(workspace_dir, config["blend_file"])))

        if config["extensions"]:
            require_extension_support(version)
            modules = install_extensions(
                [_rlocation(runfiles, path) for path in config["extensions"]],
                Path(env["BLENDER_USER_EXTENSIONS"]),
            )
            command.extend(["--addons", ",".join(modules)])
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    # Extensions are provided by Bazel so nothing is fetched by default. This
    # can be overridden with `--online-mode`.
    if supports_offline_mode(version):
        command.append("--offline-mode")
    command.extend(sys.argv[1:])

    # Blender replaces this process where possible so that it's Blender which
    # receives signals (e.g. `Ctrl+C` in the terminal `bazel run` was started
    # from) and whose exit status is reported.
    if hasattr(os, "execve") and platform.system() != "Windows":
        sys.stdout.flush()
        sys.stderr.flush()
        os.chdir(workspace_dir)
        os.execve(command[0], command, env)

    # Windows has no equivalent: `exec` there starts a new process and exits
    # the current one without waiting for it.
    result = subprocess.run(command, env=env, cwd=workspace_dir, check=False)
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
