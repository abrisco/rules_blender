"""Ensure a `.blend` file only refers to files that were declared in Bazel.

This script runs inside of Blender before any user provided script.
"""

import fnmatch
import glob
import json
import os
import re
import sys
from pathlib import Path

import bpy

RULES_BLENDER_DEPS_FILE = "RULES_BLENDER_DEPS_FILE"

# Tokens Blender replaces with a tile number.
TILE_TOKENS = ("<UDIM>", "<UVTILE>")

# Files saved by Blender routinely remember the assets (e.g. brushes) that are
# bundled with Blender by the path of wherever Blender was installed.
# E.g. `/Applications/Blender.app/Contents/Resources/4.5/datafiles/assets/brushes/essentials_brushes-mesh_sculpt.blend`
BUNDLED_ASSETS_REGEX = re.compile(r"[/\\]\d+\.\d+[/\\]datafiles[/\\]assets[/\\]")


def _normalize(path: str) -> str:
    """Normalize a path for comparison. Symlinks are intentionally not resolved."""
    return os.path.normcase(os.path.normpath(path))


def _abspath(path: str, blend_dir: str) -> str:
    """Convert a path as it's stored by Blender to an absolute path."""
    # Blender prefixes any path that's relative to a `.blend` file with `//`.
    if path.startswith("//"):
        return os.path.join(blend_dir, path[len("//") :])
    return path


def _is_declared(path: str, declared: frozenset[str]) -> bool:
    """Determine if a path Blender refers to is one of the declared files.

    Args:
        path: An absolute path from the `.blend` file.
        declared: The normalized, absolute paths of all declared files.

    Returns:
        True if the path is a declared file.
    """
    normalized = _normalize(path)
    if normalized in declared:
        return True

    # Tiled images refer to a set of files.
    if any(token in path for token in TILE_TOKENS):
        pattern = glob.escape(path)
        for token in TILE_TOKENS:
            pattern = pattern.replace(glob.escape(token), "*")
        pattern = _normalize(pattern)
        return any(fnmatch.fnmatchcase(file, pattern) for file in declared)

    # Caches refer to a directory of files.
    directory = normalized.rstrip(os.sep) + os.sep
    return any(file.startswith(directory) for file in declared)


def _is_unused_bundled_asset(path: str, libraries: frozenset[str]) -> bool:
    """Determine if a path is a reference to a bundled asset that's never loaded.

    Blender remembers which bundled assets were last used (e.g. the active
    brush) but nothing is read from these paths until the asset is used again.
    This is unlike a library that links to a bundled asset, which is loaded
    from wherever Blender was installed when the `.blend` file was saved.

    Args:
        path: An absolute path from the `.blend` file.
        libraries: The normalized, absolute paths of all linked `.blend` files.

    Returns:
        True if the path can be ignored.
    """
    return bool(BUNDLED_ASSETS_REGEX.search(path)) and _normalize(path) not in libraries


def find_references() -> tuple[list[str], list[str]]:
    """Find all files the current `.blend` file refers to.

    Returns:
        The absolute paths of all files referred to and the subset of them
        that are stored in the `.blend` file as an absolute path.
    """
    blend_dir = os.path.dirname(bpy.data.filepath)
    libraries = frozenset(
        _normalize(_abspath(library.filepath, blend_dir))
        for library in bpy.data.libraries
    )

    def _collect(absolute: bool) -> list[str]:
        paths = bpy.utils.blend_paths(absolute=absolute, packed=False, local=False)
        return sorted(
            {
                path
                for path in paths
                # E.g. `<builtin>` fonts.
                if path
                and not path.startswith("<")
                and not _is_unused_bundled_asset(path, libraries)
            }
        )

    # Blender prefixes any path that's relative to a `.blend` file with `//`.
    stored_absolute = [path for path in _collect(False) if not path.startswith("//")]

    return _collect(True), stored_absolute


def _report(lines: list[str], is_error: bool, report: Path) -> None:
    """Log a message from this script.

    Args:
        lines: The lines of the message.
        is_error: Whether or not the message is an error.
        report: A file to append the message to.
    """
    lines[0] = f"{'ERROR' if is_error else 'WARNING'}: {lines[0]}"
    message = "\n".join(lines)
    print(message, file=sys.stderr)

    # The output of successful actions is not shown so warnings are written
    # somewhere the process wrapper is able to report them from.
    with report.open("a", encoding="utf-8") as stream:
        stream.write(message + "\n")


def main() -> None:
    """The main entrypoint to invoke under Blender."""
    config = json.loads(
        Path(os.environ[RULES_BLENDER_DEPS_FILE]).read_text(encoding="utf-8")
    )
    report = Path(config["report"])
    blend_file = os.path.basename(bpy.data.filepath)
    blend_dir = os.path.dirname(bpy.data.filepath)
    failed = False

    references, stored_absolute = find_references()

    if stored_absolute and config["absolute_paths"] != "allow":
        failed = True
        _report(
            [f"`{blend_file}` refers to files by absolute path:"]
            + [f"  {path}" for path in stored_absolute]
            + [
                "Absolute paths lead to different files on different machines. They"
                " can be made relative in Blender with `File > External Data > Make"
                " Paths Relative`. This check is configured by"
                " `@rules_blender//blender/settings:absolute_paths`."
            ],
            True,
            report,
        )

    declared = frozenset(_normalize(path) for path in config["declared"])
    undeclared = [path for path in references if not _is_declared(path, declared)]
    if undeclared and config["strict_deps"] != "off":
        is_error = config["strict_deps"] == "error"
        failed = failed or is_error

        lines = [f"`{blend_file}` refers to files that have not been declared:"]
        for path in undeclared:
            try:
                relative = os.path.relpath(path, blend_dir).replace(os.sep, "/")
            except ValueError:
                # E.g. a different drive on Windows.
                relative = path
            lines.append(f"  {relative}")
        lines.append(
            "Files must be added to the `data` attribute or, for `.blend` files, be a"
            " `blender_library` in the `deps` of the `blender_library` that links them."
            " This check is configured by"
            " `@rules_blender//blender/settings:strict_deps`."
        )
        _report(lines, is_error, report)

    if failed:
        sys.stderr.flush()
        sys.exit(1)


if __name__ == "__main__":
    main()
