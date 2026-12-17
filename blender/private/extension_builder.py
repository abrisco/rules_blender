"""Package and validate a Blender extension."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

from blender.private.extension_utils import (
    MANIFEST_NAME,
    parse_extension_id,
    parse_version,
    require_extension_support,
    write_archive,
)


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)

    def _src_parser(value: str) -> tuple[PurePosixPath, Path]:
        short_path, _, path = value.partition("=")
        return PurePosixPath(short_path), Path(path)

    parser.add_argument(
        "--blender",
        type=Path,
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
        "--manifest",
        type=_src_parser,
        required=True,
        help="The `short_path=path` of the manifest of the extension.",
    )
    parser.add_argument(
        "--src",
        dest="srcs",
        type=_src_parser,
        default=[],
        action="append",
        help="The `short_path=path` of a file of the extension.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="The `.zip` file to write.",
    )

    return parser.parse_args()


def collect_files(
    manifest: tuple[PurePosixPath, Path], srcs: list[tuple[PurePosixPath, Path]]
) -> list[tuple[str, Path]]:
    """Determine where each file belongs within the archive of an extension.

    The directory of the manifest is the root of the extension. Paths are
    compared by `short_path` so source and generated files can be combined.

    Args:
        manifest: The `short_path` and location of the manifest.
        srcs: The `short_path` and location of every other file.

    Returns:
        Pairs of paths within the archive and the files to write at them.
    """
    manifest_short_path, manifest_path = manifest
    root = manifest_short_path.parent

    files = {MANIFEST_NAME: manifest_path}
    outside = []
    for short_path, path in srcs:
        if short_path == manifest_short_path:
            continue
        try:
            name = short_path.relative_to(root).as_posix()
        except ValueError:
            outside.append(short_path.as_posix())
            continue
        if name in files:
            raise ValueError(f"Multiple files would be packaged as `{name}`.")
        files[name] = path

    if outside:
        raise ValueError(
            "All files of an extension must be within the directory of its"
            f" manifest (`{root}`) but the following are not:\n  "
            + "\n  ".join(sorted(outside))
        )

    if "__init__.py" not in files:
        raise ValueError(
            f"An extension requires an `__init__.py` file beside `{MANIFEST_NAME}`."
        )

    return sorted(files.items())


def main() -> None:
    """The main entrypoint."""
    args = parse_args()

    manifest_path = args.manifest[1]
    if manifest_path.name != MANIFEST_NAME:
        raise ValueError(
            f"The manifest of an extension must be named `{MANIFEST_NAME}`:"
            f" {manifest_path.name}"
        )

    # Fail early with a clear message for manifests Blender would not load.
    parse_extension_id(manifest_path.read_text(encoding="utf-8"))

    write_archive(args.output, collect_files(args.manifest, args.srcs))

    with tempfile.TemporaryDirectory(prefix="bzlblend-") as tmp_dir:
        # Blender otherwise loads config from a directory in the home of the
        # user running the build.
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("PYTHON")
        }
        user_dir = Path(tmp_dir) / "user"
        env["BLENDER_USER_RESOURCES"] = str(user_dir)
        for name in ("config", "datafiles", "extensions", "scripts"):
            env[f"BLENDER_USER_{name.upper()}"] = str(user_dir / name)

        require_extension_support(args.blender_version)

        result = subprocess.run(
            [
                str(args.blender),
                "--command",
                "extension",
                "validate",
                str(args.output),
            ],
            env=env,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
        )

    if result.returncode:
        print(result.stdout, file=sys.stderr)
        args.output.unlink()
        sys.exit(result.returncode)


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
