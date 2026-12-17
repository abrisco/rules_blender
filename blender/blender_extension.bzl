"""blender_extension"""

load(
    "//blender/private:extension.bzl",
    _BlenderExtensionInfo = "BlenderExtensionInfo",
    _blender_extension = "blender_extension",
)

blender_extension = _blender_extension
BlenderExtensionInfo = _BlenderExtensionInfo
