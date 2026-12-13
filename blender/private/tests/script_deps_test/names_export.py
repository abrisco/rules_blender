"""Export the names of all objects using a dependency of this script."""

import json
import os
from pathlib import Path

import bpy

from blender.private.tests.script_deps_test import describe


def main() -> None:
    """The main entrypoint to invoke under Blender."""
    args_data = json.loads(
        Path(os.environ["RULES_BLENDER_ARGS_FILE"]).read_text(encoding="utf-8")
    )

    names = describe.sorted_names(bpy.data.objects)
    # Bytes are written to avoid platform specific line endings.
    Path(args_data["outputs"]["names"]).write_bytes(
        ("\n".join(names) + "\n").encode("utf-8")
    )


if __name__ == "__main__":
    main()
