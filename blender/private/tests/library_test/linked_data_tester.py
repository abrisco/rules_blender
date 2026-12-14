"""Ensure data linked from other `.blend` files is available."""

import os
import unittest

import bpy


class LinkedDataTests(unittest.TestCase):
    """Test cases for a `.blend` file which links to others."""

    def test_no_missing_libraries(self) -> None:
        """Test that every linked `.blend` file was found."""
        self.assertIn("crate.blend", [library.name for library in bpy.data.libraries])
        self.assertEqual(
            [], [library.name for library in bpy.data.libraries if library.is_missing]
        )

    def test_linked_mesh(self) -> None:
        """Test that a mesh from a linked `.blend` file was loaded."""
        crate = bpy.data.objects["Crate"]
        self.assertIsNotNone(crate.library)
        self.assertEqual(4, len(crate.data.vertices))

    def test_textures(self) -> None:
        """Test that every texture, linked or not, is available."""
        self.assertIn("checker", bpy.data.images)
        for image in bpy.data.images:
            if not image.filepath:
                continue
            path = image.filepath_from_user()
            self.assertTrue(os.path.exists(path), path)


if __name__ == "__main__":
    unittest.main(argv=[__file__])
