"""The process wrapper for `BlenderExport` actions in Bazel."""

import argparse
import atexit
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

from blender.private.extension_utils import (
    install_extensions,
    parse_version,
    require_extension_support,
    supports_offline_mode,
)

RULES_BLENDER_RUNNING_UNDER_PROCESS_WRAPPER = (
    "RULES_BLENDER_RUNNING_UNDER_PROCESS_WRAPPER"
)
RULES_BLENDER_ARGS_FILE = "RULES_BLENDER_ARGS_FILE"
RULES_BLENDER_PYTHON_VERSION = "RULES_BLENDER_PYTHON_VERSION"
RULES_BLENDER_TEST_ARGS_FILE = "RULES_BLENDER_TEST_ARGS_FILE"
RULES_BLENDER_DEBUG = "RULES_BLENDER_DEBUG"
RULES_BLENDER_DEPS_FILE = "RULES_BLENDER_DEPS_FILE"

# A file written by `blend_deps_check.py` when it has something to report.
DEPS_REPORT_NAME = "deps_report.txt"

# What a file tracked by Git LFS starts with when its content has not been
# downloaded.
LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/"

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
        "--blender_version",
        type=parse_version,
        required=True,
        help="The version of Blender provided by the toolchain.",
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
        required=True,
        help="The `short_path` of the `.blend` file, as listed in `--declared_inputs`.",
    )
    parser.add_argument(
        "--workspace_name",
        required=True,
        help="The name of the runfiles directory of the main repository.",
    )
    parser.add_argument(
        "--python_version",
        default="",
        help="The `major.minor` version of the Python interpreter within Blender.",
    )
    parser.add_argument(
        "--declared_inputs",
        type=_rlocation if use_runfiles else Path,
        required=True,
        help=(
            "A file listing every file the `.blend` file is allowed to refer to"
            " as lines of `short_path<TAB>path`."
        ),
    )
    parser.add_argument(
        "--strict_deps",
        choices=["error", "warn", "off"],
        default="off",
        help="What to do when the `.blend` file refers to undeclared files.",
    )
    parser.add_argument(
        "--absolute_paths",
        choices=["error", "allow"],
        default="allow",
        help="What to do when the `.blend` file refers to files by absolute path.",
    )
    parser.add_argument(
        "--extension",
        dest="extensions",
        type=_rlocation if use_runfiles else Path,
        default=[],
        action="append",
        help="The `.zip` file of a Blender extension to install and enable.",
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


def create_tmp_dir(outputs: Sequence[Path], is_test: bool) -> Path:
    """Create a directory unique to the current invocation.

    The `.blend` file and everything it refers to are staged in this directory
    and exporters are known to write the location of files like textures into
    their outputs, relative to the output where possible. A randomly named
    directory would therefore make outputs differ on every run. For actions
    the directory is instead created beside the first output, a location which
    is unique to the action and the same relative to its outputs on every
    machine, in every sandbox and with or without path mapping.

    Args:
        outputs: The outputs of the action, if any.
        is_test: Whether or not the current invocation is a test.

    Returns:
        An empty directory.
    """
    if is_test or not outputs:
        return Path(tempfile.mkdtemp(prefix="bzlblend-", dir=os.getenv("TEST_TMPDIR")))

    output = Path(os.path.abspath(outputs[0]))
    tmp_dir = output.with_name(output.name + ".bzlblend")
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True)

    # The directory is not an output of the action so must not outlive it,
    # however the action ends, when it's not running in a sandbox.
    if RULES_BLENDER_DEBUG not in os.environ:
        atexit.register(shutil.rmtree, tmp_dir, ignore_errors=True)

    return tmp_dir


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


def _link(src: Path, dest: Path) -> None:
    """Make a file or directory available at another location.

    Args:
        src: The existing file or directory.
        dest: The location to create.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    is_dir = src.is_dir()
    try:
        os.symlink(src, dest, target_is_directory=is_dir)
        return
    except OSError:
        # Symlinks commonly require elevated privileges on Windows.
        pass

    if is_dir:
        shutil.copytree(src, dest)
        return

    try:
        os.link(src, dest)
    except OSError:
        shutil.copy2(src, dest)


def runfiles_path_of(short_path: str, workspace_name: str) -> str:
    """Convert the `short_path` of a file to its path within runfiles.

    Args:
        short_path: The `File.short_path` of a file.
        workspace_name: The name of the runfiles directory of the main repository.

    Returns:
        The runfiles path. E.g. `_main/package/file` or `other_repo/package/file`.
    """
    # Files of other repositories have a `short_path` of `../repo/path`.
    if short_path.startswith("../"):
        return short_path[len("../") :]

    return f"{workspace_name}/{short_path}"


def is_lfs_pointer(path: Path) -> bool:
    """Determine if a file is a Git LFS pointer instead of the file it points to.

    Args:
        path: The file to check.

    Returns:
        True if the content of the file has not been downloaded.
    """
    if not path.is_file():
        return False

    with path.open("rb") as stream:
        return stream.read(len(LFS_POINTER_PREFIX)) == LFS_POINTER_PREFIX


def stage_inputs(
    declared_inputs: Path, stage_dir: Path, workspace_name: str, use_runfiles: bool
) -> dict[str, Path]:
    """Lay out a `.blend` file and everything it may refer to in one directory.

    Blender stores references as paths relative to the `.blend` file but Bazel
    keeps source files and generated files in different directories. Each file
    is staged at its runfiles path, which is common to both, so a file can
    refer to another regardless of which of them are generated. Actions and
    tests therefore see the same layout, which is also that of a source tree
    in which everything was checked in.

    Args:
        declared_inputs: A file with lines of `short_path<TAB>path`.
        stage_dir: The directory to stage files in.
        workspace_name: The name of the runfiles directory of the main repository.
        use_runfiles: Whether or not files need to be located in runfiles.

    Returns:
        A map of `short_path` values to staged, absolute paths.
    """
    staged = {}
    lfs_pointers = []
    for line in declared_inputs.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        short_path, _, path = line.partition("\t")
        runfiles_path = runfiles_path_of(short_path, workspace_name)
        src = _rlocation(runfiles_path) if use_runfiles else Path(path)
        dest = stage_dir / runfiles_path
        if is_lfs_pointer(src):
            lfs_pointers.append(short_path)
        if short_path not in staged:
            # Symlinks are not resolved as Blender would otherwise look for
            # references next to whatever the symlink points to.
            _link(Path(os.path.abspath(src)), dest)
        staged[short_path] = dest

    # Blender would otherwise fail to open these or, for files like textures,
    # silently produce different outputs.
    if lfs_pointers:
        print(
            "ERROR: The following files are Git LFS pointers. Run `git lfs pull`"
            " to download them:",
            file=sys.stderr,
        )
        for short_path in sorted(lfs_pointers):
            print(f"  {short_path}", file=sys.stderr)
        sys.exit(1)

    return staged


def write_deps_config(
    args: argparse.Namespace, tmp_dir: Path, staged: Sequence[Path]
) -> Path | None:
    """Write the config for `blend_deps_check.py`.

    Args:
        args: The parsed command line arguments.
        tmp_dir: A directory unique to the current invocation.
        staged: The staged location of every declared file.

    Returns:
        The config file or None if the check is disabled.
    """
    if args.strict_deps == "off" and args.absolute_paths == "allow":
        return None

    declared = []
    for path in staged:
        if not path.is_dir():
            declared.append(str(path))
            continue

        # Everything within a declared directory is declared.
        for parent, _, files in os.walk(path, followlinks=True):
            declared.extend(os.path.join(parent, file) for file in files)

    config = tmp_dir / "deps.json"
    config.write_text(
        json.dumps(
            {
                "declared": declared,
                "strict_deps": args.strict_deps,
                "absolute_paths": args.absolute_paths,
                "report": str(tmp_dir / DEPS_REPORT_NAME),
            },
            indent=4,
        )
        + "\n",
        encoding="utf-8",
    )

    return config


def startup_flags(args: argparse.Namespace, env: dict[str, str]) -> list[str]:
    """Create the flags which depend on the version of Blender.

    This also installs the extensions Blender should enable.

    Extensions are installed in the user directory of this invocation as that
    is the only place Blender looks for them which nothing else uses.

    Args:
        args: The parsed command line arguments.
        env: The environment Blender will run in. See `blender_environ`.

    Returns:
        Flags to pass to Blender before any script.
    """
    flags = []
    try:
        version = args.blender_version

        # Versions without this flag have no online access to disable and
        # treat it as a file to open.
        if supports_offline_mode(version):
            flags.append("--offline-mode")

        # Add-ons are enabled before any script runs.
        if args.extensions:
            require_extension_support(version)
            modules = install_extensions(
                args.extensions, Path(env["BLENDER_USER_EXTENSIONS"])
            )
            flags.extend(["--addons", ",".join(modules)])
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    return flags


def blender_command(
    args: argparse.Namespace,
    blend_file: Path,
    site_dirs: Sequence[Path],
    check_deps: bool,
    flags: Sequence[str] = (),
) -> list[str]:
    """Create the command for running a script in Blender.

    Args:
        args: The parsed command line arguments.
        blend_file: The staged `.blend` file to open.
        site_dirs: Site directories to share with Blender's interpreter.
        check_deps: Whether or not to check the `.blend` file for undeclared files.
        flags: Additional flags to pass before any script. See `startup_flags`.

    Returns:
        The command.
    """

    # Dependencies of the script are made importable by sharing the `.pth`
    # files of the current venv with Blender's interpreter.
    site_paths = [str(path) for path in site_dirs]
    site_expr = f"import site; [site.addsitedir(path) for path in {site_paths!r}]"

    command = [
        str(args.blender),
        str(blend_file),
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
    ]

    command.extend(flags)

    if check_deps:
        check_script = Path(__file__).with_name("blend_deps_check.py")
        if not check_script.exists():
            raise FileNotFoundError(f"Failed to find {check_script}")
        command.extend(["--python", str(check_script)])

    command.extend(["--python", str(args.main), "--"])
    command.extend(str(arg) for arg in args.export_args)

    return command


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

    tmp_dir = create_tmp_dir([path for _, path in args.outputs], is_test)

    args_data = {
        "outputs": {key: str(path) for key, path in args.outputs},
        "arguments": args.export_args,
    }
    args_path = Path(tmp_dir) / "args.json"
    args_path.write_text(json.dumps(args_data, indent=4) + "\n")

    env = blender_environ(tmp_dir, args_path, args.python_version)

    staged = stage_inputs(
        args.declared_inputs, tmp_dir / "runfiles", args.workspace_name, use_runfiles
    )
    if args.blend_file not in staged:
        raise ValueError(f"`{args.blend_file}` is not one of the declared inputs.")

    deps_config = write_deps_config(args, tmp_dir, list(staged.values()))
    if deps_config:
        env[RULES_BLENDER_DEPS_FILE] = str(deps_config)

    site_dirs = venv_site_dirs()
    blender_args = blender_command(
        args,
        staged[args.blend_file],
        site_dirs,
        bool(deps_config),
        startup_flags(args, env),
    )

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

    # Blender's output is only shown for failures so surface any warnings.
    deps_report = tmp_dir / DEPS_REPORT_NAME
    if deps_report.exists():
        print(deps_report.read_text(encoding="utf-8"), file=sys.stderr)


if __name__ == "__main__":
    main()
