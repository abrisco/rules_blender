"""blender_library"""

BlendInfo = provider(
    doc = "Information about a `.blend` file and the files it refers to.",
    fields = {
        "blend_file": "File: The `.blend` file.",
        "transitive_blend_files": "Depset[File]: The `.blend` file and every `.blend` file it links to, directly or indirectly.",
        "transitive_data": "Depset[File]: All other files (e.g. textures) referred to by any of `transitive_blend_files`.",
    },
)

def _blender_library_impl(ctx):
    blend_file = ctx.file.blend_file

    transitive_blend_files = depset(
        [blend_file],
        transitive = [dep[BlendInfo].transitive_blend_files for dep in ctx.attr.deps],
    )
    transitive_data = depset(
        ctx.files.data,
        transitive = [dep[BlendInfo].transitive_data for dep in ctx.attr.deps],
    )

    runfiles = ctx.runfiles(
        transitive_files = depset(transitive = [transitive_blend_files, transitive_data]),
    )
    for target in ctx.attr.data + ctx.attr.deps:
        runfiles = runfiles.merge(target[DefaultInfo].default_runfiles)

    return [
        DefaultInfo(
            files = depset([blend_file]),
            runfiles = runfiles,
        ),
        BlendInfo(
            blend_file = blend_file,
            transitive_blend_files = transitive_blend_files,
            transitive_data = transitive_data,
        ),
    ]

blender_library = rule(
    doc = """\
A `.blend` file and everything it refers to.

Blender files commonly refer to other files: collections and objects linked from
other `.blend` files, image textures, fonts, caches, etc. This rule describes those
references so that any target which consumes the `.blend` file has them available.

```python
load("@rules_blender//blender:blender_gltf_export.bzl", "blender_gltf_export")
load("@rules_blender//blender:blender_library.bzl", "blender_library")

# `crate.blend` has a material which uses `textures/wood.png`.
blender_library(
    name = "crate",
    blend_file = "crate.blend",
    data = ["textures/wood.png"],
)

# `level.blend` links a collection from `crate.blend`.
blender_library(
    name = "level",
    blend_file = "level.blend",
    deps = [":crate"],
)

blender_gltf_export(
    name = "level_glb",
    blend_file = ":level",
)
```

Blender stores references as paths relative to the `.blend` file. Before Blender
runs, every file is laid out by its runfiles path (`repository/package/name`),
whether it is a source file or the output of another rule. A `.blend` file can
therefore refer to generated files, and a generated `.blend` file can refer to
source files, so long as the paths line up as if everything had been checked in.

```python
# `level.blend` uses `baked/lightmap.png`, which does not exist in the source tree.
blender_export(
    name = "bake",
    outs = {"baked/lightmap.png": "lightmap"},
    blend_file = "lighting.blend",
    script = "bake.py",
)

blender_library(
    name = "level",
    blend_file = "level.blend",
    data = ["baked/lightmap.png"],
)
```

Actions fail if a `.blend` file refers to anything that has not been declared or
refers to anything by absolute path. See `@rules_blender//blender/settings:strict_deps`
and `@rules_blender//blender/settings:absolute_paths`.
""",
    implementation = _blender_library_impl,
    attrs = {
        "blend_file": attr.label(
            doc = "The `.blend` file.",
            allow_single_file = [".blend"],
            mandatory = True,
        ),
        "data": attr.label_list(
            doc = "Files other than `.blend` files that `blend_file` refers to (e.g. image textures).",
            allow_files = True,
        ),
        "deps": attr.label_list(
            doc = "The `blender_library` targets of other `.blend` files that `blend_file` links to.",
            providers = [BlendInfo],
        ),
    },
    provides = [BlendInfo],
)
