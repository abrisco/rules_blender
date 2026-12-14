"""blender_library"""

load(
    "//blender/private:library.bzl",
    _BlendInfo = "BlendInfo",
    _blender_library = "blender_library",
)

blender_library = _blender_library
BlendInfo = _BlendInfo
