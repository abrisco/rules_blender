"""Ensure the `scene_tools` extension works on a scene."""

import unittest

import bpy


class SceneToolsTests(unittest.TestCase):
    """Test cases for a Blender process with `scene_tools` enabled."""

    def test_count_meshes(self) -> None:
        """Test that the operator of the extension counts meshes."""
        self.assertEqual("MESH", bpy.data.objects["Suzanne"].type)
        self.assertEqual({"FINISHED"}, bpy.ops.scene.scene_tools_count_meshes())
        self.assertEqual(1, bpy.context.scene["mesh_count"])


if __name__ == "__main__":
    unittest.main(argv=[__file__])
