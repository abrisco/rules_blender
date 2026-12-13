"""The process wrapper for `BlenderExport` actions in Bazel."""

import argparse
import json
import logging
import os
import re
import shutil
import site
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Sequence

from python.runfiles import Runfiles

RULES_BLENDER_RUNNING_UNDER_PROCESS_WRAPPER = (
    "RULES_BLENDER_RUNNING_UNDER_PROCESS_WRAPPER"
)
RULES_BLENDER_ARGS_FILE = "RULES_BLENDER_ARGS_FILE"
RULES_BLENDER_PYTHON_VERSION = "RULES_BLENDER_PYTHON_VERSION"
RULES_BLENDER_TEST_ARGS_FILE = "RULES_BLENDER_TEST_ARGS_FILE"
RULES_BLENDER_DEBUG = "RULES_BLENDER_DEBUG"

# Matches extension modules built for one specific version of CPython.
# E.g. `_speedups.cpython-311-darwin.so` or `_speedups.cp311-win_amd64.pyd`.
_EXTENSION_MODULE_REGEX = re.compile(r"\.(?:cpython-|cp)3(\d+)[^/\\]*\.(?:so|pyd)$")


def _rlocation(rlocationpath: str) -> Path:
    """Look up a runfile and ensure the file exists

    Args:
        rlocationpath: The runfile key

    Returns:
        The requested runifle.
    """
    runfiles = Runfiles.Create()
    if not runfiles:
        raise EnvironmentError("Failed to locate runfiles")
    runfile = runfiles.Rlocation(rlocationpath, os.getenv("TEST_WORKSPACE"))
    if not runfile:
        raise FileNotFoundError(f"Failed to find runfile: {rlocationpath}")
    path = Path(runfile)
    if not path.exists():
        raise FileNotFoundError(f"Runfile does not exist: ({rlocationpath}) {path}")
    return path


def parse_args(
    argv: Sequence[str] | None = None, use_runfiles: bool = False
) -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)

    def _output_parser(value: str) -> tuple[str, Path]:
        key, _, path = value.partition(":")
        return key, Path(path)

    parser.add_argument(
        "--blender",
        type=_rlocation if use_runfiles else Path,
        required=True,
        help="The path to the Blender binary.",
    )
    parser.add_argument(
        "--main",
        type=_rlocation if use_runfiles else Path,
        required=True,
        help="The path to the script entrypoint.",
    )
    parser.add_argument(
        "--output",
        dest="outputs",
        type=_output_parser,
        default=[],
        action="append",
        help="A mapping of `key:path` for output files or directories.",
    )
    parser.add_argument(
        "--blend_file",
        type=_rlocation if use_runfiles else Path,
        required=True,
        help="The path to the `.blend` file.",
    )
    parser.add_argument(
        "--python_version",
        default="",
        help="The `major.minor` version of the Python interpreter within Blender.",
    )
    parser.add_argument(
        "--export_args",
        type=json.loads,
        required=True,
        help="Arguments to pass to the export function.",
    )

    return parser.parse_args(argv)


def venv_site_dirs() -> list[Path]:
    """Locate the site directories of the venv this script is running in.

    These contain `.pth` files which point to the dependencies of the script
    Blender is going to run.

    Returns:
        The site directories or an empty list when not running in a venv.
    """
    if sys.prefix == sys.base_prefix:
        return []

    return [Path(path) for path in site.getsitepackages() if Path(path).is_dir()]


def find_incompatible_extensions(
    site_dirs: Sequence[Path], python_version: str, limit: int = 5
) -> list[Path]:
    """Find extension modules that cannot be loaded by Blender's interpreter.

    Args:
        site_dirs: Site directories whose `.pth` files point to dependencies.
        python_version: The `major.minor` version of Blender's interpreter.
        limit: The maximum number of results to return.

    Returns:
        Extension modules built for some other version of Python.
    """
    minor = python_version.partition(".")[2]
    roots = []
    for site_dir in site_dirs:
        for pth in sorted(site_dir.glob("*.pth")):
            for line in pth.read_text(encoding="utf-8").splitlines():
                if line.strip() and not line.startswith(("#", "import ")):
                    roots.append(Path(line.strip()))

    found: list[Path] = []
    for root in roots:
        for parent, _, files in os.walk(root):
            for file in files:
                match = _EXTENSION_MODULE_REGEX.search(file)
                if match and match.group(1) != minor:
                    found.append(Path(parent) / file)
                    if len(found) >= limit:
                        return found

    return found


def explain_python_mismatch(site_dirs: Sequence[Path], python_version: str) -> None:
    """Log a hint if a failure may be caused by incompatible dependencies.

    Args:
        site_dirs: Site directories whose `.pth` files point to dependencies.
        python_version: The `major.minor` version of Blender's interpreter.
    """
    current = f"{sys.version_info.major}.{sys.version_info.minor}"
    if not python_version or python_version == current:
        return

    extensions = find_incompatible_extensions(site_dirs, python_version)
    if not extensions:
        return

    print(
        f"NOTE: Scripts run in Blender's Python {python_version} interpreter but the"
        f" following dependencies were built for another version of Python (the"
        f" current toolchain is {current}) and cannot be imported:",
        file=sys.stderr,
    )
    for extension in extensions:
        print(f"  {extension}", file=sys.stderr)


def blender_environ(
    tmp_dir: Path, args_file: Path, python_version: str
) -> dict[str, str]:
    """Create the environment to run Blender in.

    Args:
        tmp_dir: A directory unique to the current invocation.
        args_file: The json file scripts read their arguments from.
        python_version: The `major.minor` version of Blender's interpreter.

    Returns:
        Environment variables for the Blender process.
    """
    # Blender bundles it's own Python so nothing about the interpreter running
    # this script should be allowed to leak into it.
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("PYTHON")
    }

    # Avoid hash randomization. Some exporters (e.g. FBX) derive ids from hashes
    # and many are sensitive to the iteration order of sets.
    env["PYTHONHASHSEED"] = "0"
    env["PYTHONNOUSERSITE"] = "1"

    # Blender otherwise loads scripts, extensions and config from a directory
    # in the home of the user running the build.
    user_dir = tmp_dir / "user"
    env["BLENDER_USER_RESOURCES"] = str(user_dir)
    for name in ("config", "datafiles", "extensions", "scripts"):
        env[f"BLENDER_USER_{name.upper()}"] = str(user_dir / name)

    env[RULES_BLENDER_RUNNING_UNDER_PROCESS_WRAPPER] = "1"
    env[RULES_BLENDER_ARGS_FILE] = str(args_file)
    env[RULES_BLENDER_PYTHON_VERSION] = python_version

    return env


def main() -> None:
    """The main entrypoint."""
    if RULES_BLENDER_DEBUG in os.environ:
        logging.basicConfig(level=logging.DEBUG)

    argv = None
    use_runfiles = False
    is_test = RULES_BLENDER_TEST_ARGS_FILE in os.environ
    if is_test:
        argv = (
            _rlocation(os.environ[RULES_BLENDER_TEST_ARGS_FILE])
            .read_text(encoding="utf-8")
            .splitlines()
        )
        use_runfiles = True

    args = parse_args(argv, use_runfiles)

    # Dependencies of the script are made importable by sharing the `.pth`
    # files of the current venv with Blender's interpreter.
    site_dirs = venv_site_dirs()
    site_paths = [str(path) for path in site_dirs]
    site_expr = f"import site; [site.addsitedir(path) for path in {site_paths!r}]"

    blender_args = [
        str(args.blender),
        str(args.blend_file),
        "--offline-mode",
        "--background",
        # Ignore any preferences, startup file or add-ons a user has installed.
        "--factory-startup",
        # Blender only ever runs the Python interpreter it bundles. This flag
        # allows that interpreter to read the `PYTHON*` variables set below as
        # there is otherwise no way to disable hash randomization.
        "--python-use-system-env",
        # Blender otherwise exits successfully when a script raises.
        "--python-exit-code",
        "1",
        "--python-expr",
        site_expr,
        "--python",
        str(args.main),
        "--",
    ] + args.export_args

    tmp_dir = Path(tempfile.mkdtemp(prefix="bzlblend-", dir=os.getenv("TEST_TMPDIR")))

    args_data = {
        "outputs": {key: str(path) for key, path in args.outputs},
        "arguments": args.export_args,
    }
    args_path = Path(tmp_dir) / "args.json"
    args_path.write_text(json.dumps(args_data, indent=4) + "\n")

    env = blender_environ(tmp_dir, args_path, args.python_version)

    logging.debug("Command: `%s`", " ".join(blender_args))
    result = subprocess.run(
        blender_args,
        env=env,
        check=False,
        stderr=sys.stderr if is_test else subprocess.STDOUT,
        stdout=sys.stdout if is_test else subprocess.PIPE,
    )

    if is_test:
        if result.returncode:
            explain_python_mismatch(site_dirs, args.python_version)
        sys.exit(result.returncode)

    if result.returncode:
        print(result.stdout.decode("utf-8"), file=sys.stderr)
        explain_python_mismatch(site_dirs, args.python_version)
        sys.exit(result.returncode)

    # Scripts can fail without raising (e.g. an operator that reports an error)
    # so to ensure errors are correctly logged, check that all outputs exist.
    for _, output in args.outputs:
        if not output.exists():
            print(result.stdout.decode("utf-8"), file=sys.stderr)
            explain_python_mismatch(site_dirs, args.python_version)
            sys.exit(1)

    shutil.rmtree(tmp_dir)


if __name__ == "__main__":
    main()
