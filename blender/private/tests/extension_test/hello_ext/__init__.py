"""An extension which adds an operator that names the active scene."""

import bpy

from .naming import scene_name


# pylint: disable-next=too-few-public-methods
class HelloOperator(bpy.types.Operator):  # type: ignore[misc]
    """Rename the current scene."""

    bl_idname = "scene.hello_ext_rename"
    bl_label = "Rename Scene"

    def execute(self, context: bpy.types.Context) -> set[str]:
        """Run the operator."""
        context.scene.name = scene_name()
        return {"FINISHED"}


def register() -> None:
    """Called by Blender when the extension is enabled."""
    bpy.utils.register_class(HelloOperator)


def unregister() -> None:
    """Called by Blender when the extension is disabled."""
    bpy.utils.unregister_class(HelloOperator)
