"""A toolchain for Blender"""

load("@rules_venv//python:py_info.bzl", "PyInfo")

TOOLCHAIN_TYPE = str(Label("//blender:toolchain_type"))

BlenderToolchainInfo = provider(
    doc = "TODO",
    fields = {
        "all_files": "Depset[File]: All source files needed for blender actions.",
        "blender": "FileToRun: The blender executable.",
        "bpy": "Target: The `bpy` `py_library` target.",
        "is_local": "Whether or not the toolchain is backed by host-installed blender.",
        "python_version": "str: The `major.minor` version of the Python interpreter bundled with Blender (e.g. `3.13`). This is the interpreter all scripts run in. An empty string if unknown.",
        "template_vars": "TemplateVariableInfo: Expandable template variables.",
    },
)

def _rlocationpath(file, workspace_name):
    if file.short_path.startswith("../"):
        return file.short_path[len("../"):]

    return "{}/{}".format(workspace_name, file.short_path)

def _blender_toolchain_impl(ctx):
    all_files = []
    if DefaultInfo in ctx.attr.blender:
        all_files.extend([
            ctx.attr.blender[DefaultInfo].files,
            ctx.attr.blender[DefaultInfo].default_runfiles.files,
        ])

    vars = {
        "BLENDER": ctx.executable.blender.path,
        "BLENDER_PYTHON_VERSION": ctx.attr.python_version,
        "BLENDER_RLOCATIONPATH": _rlocationpath(ctx.executable.blender, ctx.workspace_name),
    }

    template_vars = platform_common.TemplateVariableInfo(vars)

    info = BlenderToolchainInfo(
        blender = ctx.executable.blender,
        bpy = ctx.attr.bpy,
        all_files = depset(transitive = all_files),
        is_local = ctx.attr.is_local,
        python_version = ctx.attr.python_version,
        template_vars = template_vars,
    )

    return [
        platform_common.ToolchainInfo(
            blender = info,
        ),
        template_vars,
    ]

blender_toolchain = rule(
    doc = "Define a toolchain for Blender rules.",
    implementation = _blender_toolchain_impl,
    attrs = {
        "blender": attr.label(
            doc = "The path to a Blender binary.",
            cfg = "exec",
            executable = True,
            allow_single_file = True,
            mandatory = True,
        ),
        "bpy": attr.label(
            doc = "The label to a [Blender Python API, `bpy`](https://docs.blender.org/api/current/index.html) target.",
            providers = [PyInfo],
            mandatory = True,
        ),
        "is_local": attr.bool(
            doc = "Whether or not the toolchain is backed by a host installed Blender.",
            default = False,
        ),
        "python_version": attr.string(
            doc = "The `major.minor` version of the Python interpreter bundled with Blender (e.g. `3.13`). Scripts run in this interpreter no matter what Python toolchain is registered so any dependencies of scripts must be compatible with it.",
        ),
    },
    provides = [platform_common.ToolchainInfo],
)

def _current_blender_bpy_library_impl(ctx):
    toolchain = ctx.toolchains[TOOLCHAIN_TYPE].blender

    target = toolchain.bpy

    return [
        DefaultInfo(
            files = target[DefaultInfo].files,
            runfiles = target[DefaultInfo].default_runfiles,
        ),
        target[PyInfo],
        target[InstrumentedFilesInfo],
    ]

current_blender_bpy_library = rule(
    doc = "A rule for exposing the [Blender Python API, `bpy`](https://docs.blender.org/api/current/index.html)",
    implementation = _current_blender_bpy_library_impl,
    toolchains = [TOOLCHAIN_TYPE],
    provides = [PyInfo],
)
