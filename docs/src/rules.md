# Rules

Each rule is defined in its own file under `@rules_blender//blender` and should
be loaded from there. All public symbols are also re-exported from
`@rules_blender//blender:defs.bzl`.

## Exporting

| file | symbols | description |
| --- | --- | --- |
| [blender_export.bzl](./rules/blender_export.md) | `blender_export` | Run an arbitrary Blender script to produce outputs. |
| [blender_gltf_export.bzl](./rules/blender_gltf_export.md) | `blender_gltf_export` | Export to glTF 2.0 (`.glb` or `.gltf`). |
| [blender_fbx_export.bzl](./rules/blender_fbx_export.md) | `blender_fbx_export` | Export to FBX. |
| [blender_obj_export.bzl](./rules/blender_obj_export.md) | `blender_obj_export` | Export to Wavefront OBJ. |
| [blender_usd_export.bzl](./rules/blender_usd_export.md) | `blender_usd_export` | Export to USD (`.usdc`, `.usda` or `.usdz`). |

## Rendering

| file | symbols | description |
| --- | --- | --- |
| [blender_render.bzl](./rules/blender_render.md) | `blender_render` | Render images of a scene. |

## Testing

| file | symbols | description |
| --- | --- | --- |
| [blender_test.bzl](./rules/blender_test.md) | `blender_test` | Run a Blender script as a test. |

## Toolchains

| file | symbols | description |
| --- | --- | --- |
| [blender_toolchain.bzl](./rules/blender_toolchain.md) | `blender_toolchain`, `current_blender_bpy_library`, `BlenderToolchainInfo` | Define Blender toolchains and access `bpy`. |
