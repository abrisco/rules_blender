"""Rules for exporting `.blend` files to common interchange formats."""

load(":blender.bzl", "blender_common")
load(":toolchain.bzl", "TOOLCHAIN_TYPE")

# Operator arguments which are owned by the rules.
_RESERVED_OPERATOR_ARGS = [
    "check_existing",
    "export_format",
    "export_selected",
    "export_selected_objects",
    "export_texture_dir",
    "filepath",
    "selected_objects_only",
    "use_selection",
]

_EXPORT_ATTRS = blender_common.BASE_ATTRS | {
    "collections": attr.string_list(
        doc = "The names of collections to export, including the objects of any child collections. If neither this nor `objects` is set, the entire scene is exported.",
    ),
    "objects": attr.string_list(
        doc = "The names of objects to export in addition to anything matched by `collections`.",
    ),
    "operator_args": attr.string_dict(
        doc = "Additional arguments for the Blender export operator. Values are json encoded (e.g. `{\"export_tangents\": \"true\", \"export_image_format\": \"\\\"WEBP\\\"\"}`) and take precedence over what other attributes set.",
    ),
    "out": attr.string(
        doc = "The name of the output without an extension. Defaults to the name of the target.",
    ),
    "scene": attr.string(
        doc = "The name of the scene to export. Defaults to whichever scene was active when the `.blend` file was saved.",
    ),
    "_exporter": attr.label(
        cfg = "exec",
        allow_single_file = [".py"],
        default = Label("//blender/private:exporter.py"),
    ),
}

def _export(*, ctx, format, output, output_map, operator_args, output_dirs = []):
    """Run an export using the shared exporter script.

    Args:
        ctx (ctx): The rule's context object.
        format (str): The format as it's known to `exporter.py`.
        output (str): The key in `output_map` of the output passed to the operator.
        output_map (dict): A mapping of unique keys to declared output `File`s.
        operator_args (dict): Arguments for the Blender export operator.
        output_dirs (list): Keys from `output_map` which are directories.

    Returns:
        list: The providers for an export rule.
    """
    operator_args = dict(operator_args)
    for key, value in ctx.attr.operator_args.items():
        if key in _RESERVED_OPERATOR_ARGS:
            fail("`{}` is set by {} and cannot be used in `operator_args`.".format(
                key,
                ctx.label,
            ))
        operator_args[key] = json.decode(value)

    config = {
        "collections": ctx.attr.collections,
        "format": format,
        "objects": ctx.attr.objects,
        "operator_args": operator_args,
        "output": output,
        "output_dirs": output_dirs,
        "scene": ctx.attr.scene,
    }

    return blender_common.run_export(
        ctx = ctx,
        script_info = struct(
            main = ctx.file._exporter,
            target = None,
        ),
        output_map = output_map,
        export_args = [json.encode(config)],
    )

def _out_name(ctx):
    return ctx.attr.out or ctx.label.name

def _blender_gltf_export_impl(ctx):
    name = _out_name(ctx)
    operator_args = {
        "export_animations": ctx.attr.animations,
        "export_apply": ctx.attr.apply_modifiers,
        "export_cameras": ctx.attr.cameras,
        "export_draco_mesh_compression_enable": ctx.attr.draco,
        "export_extras": ctx.attr.custom_properties,
        "export_lights": ctx.attr.lights,
        "export_yup": ctx.attr.y_up,
    }

    output_dirs = []
    if ctx.attr.format == "glb":
        output = "glb"
        operator_args["export_format"] = "GLB"
        output_map = {
            "glb": ctx.actions.declare_file("{}.glb".format(name)),
        }
    else:
        output = "gltf"
        textures = ctx.actions.declare_directory("{}_textures".format(name))
        operator_args["export_format"] = "GLTF_SEPARATE"
        operator_args["export_texture_dir"] = textures.basename
        output_dirs.append("textures")
        output_map = {
            "bin": ctx.actions.declare_file("{}.bin".format(name)),
            "gltf": ctx.actions.declare_file("{}.gltf".format(name)),
            "textures": textures,
        }

    return _export(
        ctx = ctx,
        format = "gltf",
        output = output,
        output_map = output_map,
        output_dirs = output_dirs,
        operator_args = operator_args,
    )

blender_gltf_export = rule(
    doc = """\
Export a `.blend` file to [glTF 2.0](https://www.khronos.org/gltf/).

```python
load("@rules_blender//blender:blender_gltf_export.bzl", "blender_gltf_export")

blender_gltf_export(
    name = "hero",
    blend_file = "hero.blend",
    collections = ["Export"],
)
```

Outputs by `format` (each also available in an output group named `blender_export_{key}`):

| format | outputs |
| --- | --- |
| `glb` | `{out}.glb` |
| `gltf` | `{out}.gltf`, `{out}.bin` and a `{out}_textures` directory |
""",
    implementation = _blender_gltf_export_impl,
    attrs = _EXPORT_ATTRS | {
        "animations": attr.bool(
            doc = "Export animations.",
            default = True,
        ),
        "apply_modifiers": attr.bool(
            doc = "Apply modifiers (excluding armatures) to meshes. Note that Blender does not apply modifiers to meshes with shape keys.",
            default = True,
        ),
        "cameras": attr.bool(
            doc = "Export cameras.",
        ),
        "custom_properties": attr.bool(
            doc = "Export custom properties as glTF extras.",
        ),
        "draco": attr.bool(
            doc = "Compress meshes using Draco.",
        ),
        "format": attr.string(
            doc = "The glTF flavor to produce.",
            default = "glb",
            values = ["glb", "gltf"],
        ),
        "lights": attr.bool(
            doc = "Export punctual lights.",
        ),
        "y_up": attr.bool(
            doc = "Convert to the glTF convention of +Y up.",
            default = True,
        ),
    },
    toolchains = [TOOLCHAIN_TYPE],
)

_AXES = ["X", "Y", "Z", "-X", "-Y", "-Z"]

def _parse_scale(ctx):
    scale = ctx.attr.global_scale
    if not scale.replace(".", "", 1).isdigit():
        fail("`global_scale` of {} must be a positive number but got: `{}`".format(
            ctx.label,
            scale,
        ))
    return float(scale)

def _blender_fbx_export_impl(ctx):
    operator_args = {
        "axis_forward": ctx.attr.axis_forward,
        "axis_up": ctx.attr.axis_up,
        "bake_anim": ctx.attr.animations,
        "embed_textures": ctx.attr.embed_textures,
        "global_scale": _parse_scale(ctx),
        "use_mesh_modifiers": ctx.attr.apply_modifiers,
    }

    # Textures can only be embedded when they're being copied. Otherwise they're
    # referred to by name as any other path would lead into the sandbox.
    operator_args["path_mode"] = "COPY" if ctx.attr.embed_textures else "STRIP"

    return _export(
        ctx = ctx,
        format = "fbx",
        output = "fbx",
        output_map = {
            "fbx": ctx.actions.declare_file("{}.fbx".format(_out_name(ctx))),
        },
        operator_args = operator_args,
    )

blender_fbx_export = rule(
    doc = """\
Export a `.blend` file to a binary FBX file named `{out}.fbx`.

```python
load("@rules_blender//blender:blender_fbx_export.bzl", "blender_fbx_export")

blender_fbx_export(
    name = "hero",
    blend_file = "hero.blend",
    collections = ["Export"],
)
```
""",
    implementation = _blender_fbx_export_impl,
    attrs = _EXPORT_ATTRS | {
        "animations": attr.bool(
            doc = "Bake and export animations.",
            default = True,
        ),
        "apply_modifiers": attr.bool(
            doc = "Apply modifiers (excluding armatures) to meshes.",
            default = True,
        ),
        "axis_forward": attr.string(
            doc = "The forward axis of the exported file.",
            default = "-Z",
            values = _AXES,
        ),
        "axis_up": attr.string(
            doc = "The up axis of the exported file.",
            default = "Y",
            values = _AXES,
        ),
        "embed_textures": attr.bool(
            doc = "Embed textures in the FBX file. Textures must be available to the action via `data` or be packed in the `.blend` file. When disabled, textures are referred to by file name only.",
        ),
        "global_scale": attr.string(
            doc = "The scale to apply to all exported objects.",
            default = "1.0",
        ),
    },
    toolchains = [TOOLCHAIN_TYPE],
)

def _blender_obj_export_impl(ctx):
    name = _out_name(ctx)
    output_map = {
        "obj": ctx.actions.declare_file("{}.obj".format(name)),
    }
    if ctx.attr.materials:
        output_map["mtl"] = ctx.actions.declare_file("{}.mtl".format(name))

    return _export(
        ctx = ctx,
        format = "obj",
        output = "obj",
        output_map = output_map,
        operator_args = {
            "apply_modifiers": ctx.attr.apply_modifiers,
            "export_materials": ctx.attr.materials,
            "export_triangulated_mesh": ctx.attr.triangulate,
            "global_scale": _parse_scale(ctx),
            # Any other path to a texture would lead into the sandbox.
            "path_mode": "STRIP",
        },
    )

blender_obj_export = rule(
    doc = """\
Export a `.blend` file to a Wavefront OBJ file named `{out}.obj`, with a `{out}.mtl` beside it when `materials` is enabled.

```python
load("@rules_blender//blender:blender_obj_export.bzl", "blender_obj_export")

blender_obj_export(
    name = "crate",
    blend_file = "crate.blend",
    triangulate = True,
)
```
""",
    implementation = _blender_obj_export_impl,
    attrs = _EXPORT_ATTRS | {
        "apply_modifiers": attr.bool(
            doc = "Apply modifiers to meshes.",
            default = True,
        ),
        "global_scale": attr.string(
            doc = "The scale to apply to all exported objects.",
            default = "1.0",
        ),
        "materials": attr.bool(
            doc = "Export materials to a `.mtl` file. Textures are referred to by file name only.",
            default = True,
        ),
        "triangulate": attr.bool(
            doc = "Triangulate all faces.",
        ),
    },
    toolchains = [TOOLCHAIN_TYPE],
)

def _blender_usd_export_impl(ctx):
    return _export(
        ctx = ctx,
        format = "usd",
        output = "usd",
        output_map = {
            "usd": ctx.actions.declare_file("{}.{}".format(_out_name(ctx), ctx.attr.format)),
        },
        operator_args = {
            "export_animation": ctx.attr.animations,
            "export_materials": ctx.attr.materials,
        },
    )

blender_usd_export = rule(
    doc = """\
Export a `.blend` file to [USD](https://openusd.org/) as `{out}.{format}`.

```python
load("@rules_blender//blender:blender_usd_export.bzl", "blender_usd_export")

blender_usd_export(
    name = "level",
    blend_file = "level.blend",
    format = "usdz",
)
```

Only `usdz` produces a self-contained file. Textures are not copied for `usdc` and `usda`, which refer to them where Blender found them.
""",
    implementation = _blender_usd_export_impl,
    attrs = _EXPORT_ATTRS | {
        "animations": attr.bool(
            doc = "Export animations as time samples.",
        ),
        "format": attr.string(
            doc = "The USD file format to produce.",
            default = "usdc",
            values = ["usda", "usdc", "usdz"],
        ),
        "materials": attr.bool(
            doc = "Export materials.",
            default = True,
        ),
    },
    toolchains = [TOOLCHAIN_TYPE],
)
