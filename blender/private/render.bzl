"""blender_render"""

load(":blender.bzl", "blender_common")
load(":toolchain.bzl", "TOOLCHAIN_TYPE")

# For each format: The extension of the files it's written to and whether or
# not it can store an alpha channel.
_FORMATS = {
    "jpeg": struct(extension = "jpg", has_alpha = False),
    "open_exr": struct(extension = "exr", has_alpha = True),
    "png": struct(extension = "png", has_alpha = True),
    "tiff": struct(extension = "tif", has_alpha = True),
    "webp": struct(extension = "webp", has_alpha = True),
}

# Scene properties which are owned by the rule.
_RESERVED_SETTINGS = [
    "camera",
    "cycles.device",
    "render.engine",
    "render.filepath",
    "render.image_settings.file_format",
    "render.use_file_extension",
]

# The number of digits frame numbers are padded to in the names of outputs.
_FRAME_DIGITS = 4

def _frame_name(frame):
    digits = str(frame)
    return "0" * (_FRAME_DIGITS - len(digits)) + digits

def _blender_render_impl(ctx):
    name = ctx.attr.out or ctx.label.name
    format = _FORMATS[ctx.attr.format]

    if ctx.attr.transparent and not format.has_alpha:
        fail("`transparent` of {} requires a format with an alpha channel but `format` is `{}`.".format(
            ctx.label,
            ctx.attr.format,
        ))

    for attr in ["width", "height", "samples", "threads"]:
        if getattr(ctx.attr, attr) < 0:
            fail("`{}` of {} must not be negative.".format(attr, ctx.label))

    if ctx.attr.samples and ctx.attr.engine == "workbench":
        fail("`samples` of {} cannot be used with the `workbench` engine.".format(ctx.label))

    if ctx.attr.device != "cpu" and ctx.attr.engine != "cycles":
        fail("`device` of {} can only be set for the `cycles` engine. `{}` always renders on a GPU.".format(
            ctx.label,
            ctx.attr.engine,
        ))

    settings = {}
    for key, value in ctx.attr.settings.items():
        if key in _RESERVED_SETTINGS or key.startswith("render.use_stamp"):
            fail("`{}` is set by {} and cannot be used in `settings`.".format(
                key,
                ctx.label,
            ))
        settings[key] = json.decode(value)

    # A map of output keys to frames, where `None` is whichever frame the
    # `.blend` file was saved on.
    frames = {}
    output_map = {}
    if ctx.attr.frames:
        for frame in ctx.attr.frames:
            if frame < 0:
                fail("`frames` of {} must not contain negative frames: {}".format(ctx.label, frame))
            key = "frame_{}".format(frame)
            if key in frames:
                fail("`frames` of {} contains a duplicate frame: {}".format(ctx.label, frame))
            frames[key] = frame
            output_map[key] = ctx.actions.declare_file("{}_{}.{}".format(
                name,
                _frame_name(frame),
                format.extension,
            ))
    else:
        frames["image"] = None
        output_map["image"] = ctx.actions.declare_file("{}.{}".format(name, format.extension))

    config = {
        "camera": ctx.attr.camera,
        "device": ctx.attr.device,
        "engine": ctx.attr.engine,
        "format": ctx.attr.format,
        "frames": frames,
        "height": ctx.attr.height,
        "samples": ctx.attr.samples,
        "scene": ctx.attr.scene,
        "settings": settings,
        "threads": ctx.attr.threads,
        "transparent": ctx.attr.transparent,
        "width": ctx.attr.width,
    }

    # Only Cycles can render on the CPU. Anything else needs a GPU so what is
    # produced, and whether the action runs at all, depends on the machine.
    execution_requirements = {}
    resources = {}
    if ctx.attr.engine != "cycles" or ctx.attr.device != "cpu":
        execution_requirements["requires-gpu"] = "1"
        resources |= ctx.toolchains[TOOLCHAIN_TYPE].blender.gpu_resources

    # Bazel otherwise assumes the action uses a single core.
    if ctx.attr.threads:
        resources["cpu"] = str(ctx.attr.threads)

    providers = blender_common.run_export(
        ctx = ctx,
        script_info = struct(
            main = ctx.file._renderer,
            target = None,
        ),
        output_map = output_map,
        export_args = [json.encode(config)],
        mnemonic = "BlenderRender",
        progress_message = "Rendering %{label}",
        execution_requirements = execution_requirements,
        resources = resources,
    )

    return [provider for provider in providers if type(provider) != "OutputGroupInfo"]

blender_render = rule(
    doc = """\
Render images of a scene in a `.blend` file.

```python
load("@rules_blender//blender:blender_render.bzl", "blender_render")

blender_render(
    name = "hero_icon",
    blend_file = "hero.blend",
    camera = "IconCamera",
    width = 256,
    height = 256,
    samples = 64,
    transparent = True,
)
```

The target above produces `hero_icon.png`. When `frames` is set, one image is
produced for each frame and named `{out}_{frame}.{extension}` with the frame
padded to 4 digits (e.g. `hero_icon_0012.png`).

Anything the attributes of this rule do not cover can be set with `settings`
and whatever is left unset is taken from the scene as it was saved in the
`.blend` file.

### Render engines

Scenes are rendered with Cycles on the CPU by default, whichever engine the
scene was saved with, as it's the only combination which does not need a GPU.
Rendering the same inputs with the same version of Blender on the same
platform produces byte for byte identical images. Images rendered on
different platforms or kinds of CPU are expected to differ slightly.

### Rendering on GPUs

Cycles renders on GPUs when `device` is set and EEVEE (`eevee`) and Workbench
(`workbench`) always do, which on Linux also means a display or a driver
capable of headless rendering. What these produce depends on the hardware and
drivers of the machine running the action, which fails if it has no usable GPU
instead of falling back to the CPU. Unlike with the CPU, rendering the same
inputs twice on the same GPU is not guaranteed to produce identical images.

Bazel has no knowledge of which machines have a GPU so it's up to each target
to say where its action should run. With remote execution this is done with
the attributes common to all rules, using whatever properties or constraints
identify the workers which have GPUs:

```python
blender_render(
    name = "hero_icon",
    blend_file = "hero.blend",
    device = "gpu",
    # Either properties the remote execution service routes on...
    exec_properties = {"Pool": "gpu"},
    # ...or constraints only matched by an execution platform with GPUs.
    exec_compatible_with = ["//platforms:gpu"],
)
```

These actions are also given the `requires-gpu` execution requirement, which
has no effect on its own but can be matched by flags like
`--modify_execution_info` and `--strategy_regexp`.

Any metadata Blender would otherwise save in images (date, render time, the
path of the `.blend` file, etc.) is disabled as it differs on every build.
""",
    implementation = _blender_render_impl,
    attrs = blender_common.BASE_ATTRS | {
        "camera": attr.string(
            doc = "The name of the camera object to render from. Defaults to the active camera of the scene.",
        ),
        "device": attr.string(
            doc = "What Cycles renders with. `gpu` uses every GPU of the first backend which has any, in the order `optix`, `cuda`, `hip`, `oneapi`, `metal`. A backend can also be named to use nothing else. See [Rendering on GPUs](#rendering-on-gpus).",
            default = "cpu",
            values = ["cpu", "gpu", "cuda", "hip", "metal", "oneapi", "optix"],
        ),
        "engine": attr.string(
            doc = "The render engine to use. See [Render engines](#render-engines).",
            default = "cycles",
            values = ["cycles", "eevee", "workbench"],
        ),
        "format": attr.string(
            doc = "The file format of the images. These are written to files with the extensions `jpg`, `exr`, `png`, `tif` and `webp` respectively.",
            default = "png",
            values = sorted(_FORMATS.keys()),
        ),
        "frames": attr.int_list(
            doc = "The frames to render. If unset, the frame the `.blend` file was saved on is rendered to a single image.",
        ),
        "height": attr.int(
            doc = "The height of the images in pixels. Defaults to that of the scene. If either this or `width` is set, the resolution scale of the scene is ignored.",
        ),
        "out": attr.string(
            doc = "The name of the output without an extension. Defaults to the name of the target.",
        ),
        "samples": attr.int(
            doc = "The number of samples to render each pixel with. Defaults to that of the scene. Not available for `workbench`.",
        ),
        "scene": attr.string(
            doc = "The name of the scene to render. Defaults to whichever scene was active when the `.blend` file was saved.",
        ),
        "settings": attr.string_dict(
            doc = "Additional properties to set on the scene before rendering. Keys are paths relative to the scene and values are json encoded (e.g. `{\"cycles.use_denoising\": \"false\", \"render.image_settings.compression\": \"90\", \"view_settings.view_transform\": \"\\\"Standard\\\"\"}`). These take precedence over what other attributes set.",
        ),
        "threads": attr.int(
            doc = "The number of threads to render with, which is also the number of cores the action reserves (see `resources` of `blender_toolchain`). Defaults to that of the scene, which is one per core unless the `.blend` file was saved with a fixed number, and reserves whatever the toolchain does.",
        ),
        "transparent": attr.bool(
            doc = "Render the background as transparent. Requires a `format` with an alpha channel.",
        ),
        "width": attr.int(
            doc = "The width of the images in pixels. Defaults to that of the scene. If either this or `height` is set, the resolution scale of the scene is ignored.",
        ),
        "_renderer": attr.label(
            cfg = "exec",
            allow_single_file = [".py"],
            default = Label("//blender/private:renderer.py"),
        ),
    },
    toolchains = [TOOLCHAIN_TYPE],
)
