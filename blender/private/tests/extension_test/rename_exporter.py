"""Write the name of the scene after an operator of an extension has run."""

import json
import os
from pathlib import Path

import bpy


def main() -> None:
    """The main entrypoint to invoke under Blender."""
    args_data = json.loads(
        Path(os.environ["RULES_BLENDER_ARGS_FILE"]).read_text(encoding="utf-8")
    )

    bpy.ops.scene.hello_ext_rename()

    Path(args_data["outputs"]["name"]).write_text(
        bpy.context.scene.name + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
