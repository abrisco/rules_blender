"""Ensure an extension is installed and enabled."""

import unittest

import bpy


class ExtensionTests(unittest.TestCase):
    """Test cases for a Blender process with `hello_ext` enabled."""

    def test_operator(self) -> None:
        """Test that the operator of the extension is registered and works."""
        self.assertIn("hello_ext_rename", dir(bpy.ops.scene))
        self.assertEqual({"FINISHED"}, bpy.ops.scene.hello_ext_rename())
        self.assertEqual("Hello", bpy.context.scene.name)


if __name__ == "__main__":
    unittest.main(argv=[__file__])
