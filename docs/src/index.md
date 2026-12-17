# rules_blender

## Overview

Bazel rules for [Blender](https://www.blender.org/)

## Setup

```python
bazel_dep(name = "rules_blender", version = "{version}")
```

## Exporting assets

Rules are provided for exporting `.blend` files to common interchange formats
without the need to write any Blender scripts.

| rule | format |
| --- | --- |
| [blender_gltf_export](./rules/blender_gltf_export.md) | glTF 2.0 (`.glb` or `.gltf`) |
| [blender_fbx_export](./rules/blender_fbx_export.md) | FBX |
| [blender_obj_export](./rules/blender_obj_export.md) | Wavefront OBJ |
| [blender_usd_export](./rules/blender_usd_export.md) | USD (`.usdc`, `.usda` or `.usdz`) |

```python
load("@rules_blender//blender:blender_gltf_export.bzl", "blender_gltf_export")

blender_gltf_export(
    name = "hero",
    blend_file = "hero.blend",
    # Limit the export to the contents of a collection.
    collections = ["Export"],
    # Any argument of `bpy.ops.export_scene.gltf` can be set with json values.
    operator_args = {
        "export_tangents": "true",
    },
)
```

Each rule exports the entire scene unless `collections` or `objects` are set and
all outputs are reproducible: the same inputs produce byte for byte identical
files.

For anything these rules do not cover, [blender_export](./rules/blender_export.md)
runs an arbitrary script.

## Rendering

[blender_render](./rules/blender_render.md) renders images of a scene, such as
icons and thumbnails of the assets in a `.blend` file.

```python
load("@rules_blender//blender:blender_render.bzl", "blender_render")

blender_render(
    name = "hero_icon",
    blend_file = "hero.blend",
    width = 256,
    height = 256,
    samples = 64,
    transparent = True,
)
```

Scenes are rendered with Cycles on the CPU so that no GPU is needed and the
same inputs produce byte for byte identical images on the same platform.
Cycles can also render on GPUs with `device = "gpu"`, see
[Rendering on GPUs](./rules/blender_render.md#rendering-on-gpus) for how to
send those actions to machines which have one.
