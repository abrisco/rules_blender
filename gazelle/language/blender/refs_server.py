"""A server which reports the files that `.blend` files refer to.

This script runs inside of Blender. Each line of stdin is a json request naming
a `.blend` file and each response is a single line of json written to stdout
behind `SENTINEL` (Blender itself also writes to stdout).
"""

import json
import os
import re
import sys

import bpy

SENTINEL = "@@gazelle_blender@@"

# Files saved by Blender routinely remember the assets (e.g. brushes) that are
# bundled with Blender by the path of wherever Blender was installed. Nothing
# is read from these paths unless a library links to them.
BUNDLED_ASSETS_REGEX = re.compile(r"[/\\]\d+\.\d+[/\\]datafiles[/\\]assets[/\\]")


def _abspath(path, blend_dir):
    """Convert a path as it's stored by Blender to an absolute path."""
    # Blender prefixes any path that's relative to a `.blend` file with `//`.
    if path.startswith("//"):
        path = os.path.join(blend_dir, path[len("//") :])
    return os.path.normpath(path)


def inspect(path):
    """Collect the files a `.blend` file directly refers to.

    Args:
        path: The absolute path of a `.blend` file.

    Returns:
        A json serializable description of the references.
    """
    result = bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
    if "FINISHED" not in result:
        raise RuntimeError(f"Failed to open file: {result}")

    blend_dir = os.path.dirname(bpy.data.filepath)

    # Libraries with a parent are linked by some other library and are the
    # responsibility of whichever `.blend` file links them directly.
    libraries = {
        _abspath(library.filepath, blend_dir): library.parent is None
        for library in bpy.data.libraries
    }

    def _collect(absolute):
        paths = bpy.utils.blend_paths(absolute=absolute, packed=False, local=True)
        return {
            path if not absolute else os.path.normpath(path)
            for path in paths
            # E.g. `<builtin>` fonts.
            if path
            and not path.startswith("<")
            and not (
                BUNDLED_ASSETS_REGEX.search(path)
                and _abspath(path, blend_dir) not in libraries
            )
        }

    return {
        "libraries": sorted(path for path, direct in libraries.items() if direct),
        "files": sorted(_collect(True) - set(libraries)),
        "absolute": sorted(
            path for path in _collect(False) if not path.startswith("//")
        ),
    }


def main():
    """The main entrypoint to invoke under Blender."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            response = inspect(json.loads(line)["path"])
        except Exception as exc:  # pylint: disable=broad-exception-caught
            response = {"error": f"{type(exc).__name__}: {exc}"}

        print(SENTINEL + json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
