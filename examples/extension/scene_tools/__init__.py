"""An extension which adds an operator that counts the meshes of a scene."""

import bpy


# pylint: disable-next=too-few-public-methods
class CountMeshesOperator(bpy.types.Operator):  # type: ignore[misc]
    """Store the number of mesh objects in the scene on the scene."""

    bl_idname = "scene.scene_tools_count_meshes"
    bl_label = "Count Meshes"

    def execute(self, context: bpy.types.Context) -> set[str]:
        """Run the operator."""
        context.scene["mesh_count"] = len(
            [obj for obj in context.scene.objects if obj.type == "MESH"]
        )
        return {"FINISHED"}


def register() -> None:
    """Called by Blender when the extension is enabled."""
    bpy.utils.register_class(CountMeshesOperator)


def unregister() -> None:
    """Called by Blender when the extension is disabled."""
    bpy.utils.unregister_class(CountMeshesOperator)
