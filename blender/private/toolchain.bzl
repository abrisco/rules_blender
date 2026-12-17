"""A toolchain for Blender"""

load("@rules_venv//python:py_info.bzl", "PyInfo")

TOOLCHAIN_TYPE = str(Label("//blender:toolchain_type"))

BlenderToolchainInfo = provider(
    doc = "TODO",
    fields = {
        "all_files": "Depset[File]: All source files needed for blender actions.",
        "blender": "FileToRun: The blender executable.",
        "bpy": "Target: The `bpy` `py_library` target.",
        "gpu_resources": "dict[str, str]: Local resources reserved, in addition to `resources`, by every action which renders on a GPU.",
        "is_local": "Whether or not the toolchain is backed by host-installed blender.",
        "python_version": "str: The `major.minor` version of the Python interpreter bundled with Blender (e.g. `3.13`). This is the interpreter all scripts run in. An empty string if unknown.",
        "resources": "dict[str, str]: Local resources reserved by every action which runs Blender, as a map of resource names to amounts.",
        "template_vars": "TemplateVariableInfo: Expandable template variables.",
        "version": "str: The version of Blender (e.g. `4.2.23`).",
    },
)

def _rlocationpath(file, workspace_name):
    if file.short_path.startswith("../"):
        return file.short_path[len("../"):]

    return "{}/{}".format(workspace_name, file.short_path)

def resource_requirements(resources):
    """Create the execution requirements which reserve local resources.

    Args:
        resources (dict): A map of resource names to amounts.

    Returns:
        dict: Execution requirements. These limit how many actions Bazel runs
            at once on the machine doing the build (see `--local_resources`).
    """
    return {
        "resources:{}:{}".format(name, amount): ""
        for name, amount in resources.items()
    }

def _check_resources(ctx, attr):
    resources = getattr(ctx.attr, attr)
    for name, amount in resources.items():
        if not name or ":" in name:
            fail("`{}` of {} has an invalid resource name: `{}`".format(attr, ctx.label, name))
        if not amount.replace(".", "", 1).isdigit() or float(amount) <= 0:
            fail("`{}` of {} must map `{}` to a positive number but got: `{}`".format(
                attr,
                ctx.label,
                name,
                amount,
            ))
    return resources

def _blender_toolchain_impl(ctx):
    version = ctx.attr.version.split(".")
    if len(version) not in (2, 3) or not all([part.isdigit() for part in version]):
        fail("`version` of {} must be `major.minor` or `major.minor.patch` but got: `{}`".format(
            ctx.label,
            ctx.attr.version,
        ))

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
        "BLENDER_VERSION": ctx.attr.version,
    }

    template_vars = platform_common.TemplateVariableInfo(vars)

    info = BlenderToolchainInfo(
        blender = ctx.executable.blender,
        bpy = ctx.attr.bpy,
        all_files = depset(transitive = all_files),
        gpu_resources = _check_resources(ctx, "gpu_resources"),
        is_local = ctx.attr.is_local,
        resources = _check_resources(ctx, "resources"),
        python_version = ctx.attr.python_version,
        template_vars = template_vars,
        version = ctx.attr.version,
    )

    return [
        platform_common.ToolchainInfo(
            blender = info,
        ),
        template_vars,
    ]

blender_toolchain = rule(
    doc = """\
Define a toolchain for Blender rules.

### Resources

Bazel assumes each action uses a single core and next to no memory, which is
rarely true of Blender. `resources` and `gpu_resources` describe what actions
which use this toolchain need so Bazel does not run more of them at once than
the machine can handle.

```python
blender_toolchain(
    name = "toolchain",
    blender = ":blender_bin",
    bpy = ":bpy",
    version = "4.2.23",
    # Every action which runs Blender.
    resources = {"memory": "2048"},
    # Actions which render on a GPU.
    gpu_resources = {"gpu": "1"},
)
```

`cpu` (cores) and `memory` (MB) are known to Bazel. Any other name is a custom
resource which builds must give a total for (e.g. `--local_resources=gpu=1`,
so only one action renders on a GPU at a time) or actions which reserve it
fail to run.

Resources are reserved using `resources:{name}:{amount}` execution
requirements. These only affect actions Bazel runs on the machine doing the
build and are ignored for build actions by versions of Bazel older than 9.
Remote workers are instead sized with attributes like `exec_properties`.
""",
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
        "gpu_resources": attr.string_dict(
            doc = "Local resources reserved, in addition to `resources`, by every action which renders on a GPU (e.g. `{\"gpu\": \"1\"}`). See [Resources](#resources).",
        ),
        "is_local": attr.bool(
            doc = "Whether or not the toolchain is backed by a host installed Blender.",
            default = False,
        ),
        "python_version": attr.string(
            doc = "The `major.minor` version of the Python interpreter bundled with Blender (e.g. `3.13`). Scripts run in this interpreter no matter what Python toolchain is registered so any dependencies of scripts must be compatible with it.",
        ),
        "resources": attr.string_dict(
            doc = "Local resources reserved by every action which runs Blender, as a map of resource names to amounts (e.g. `{\"memory\": \"2048\"}`). See [Resources](#resources).",
        ),
        "version": attr.string(
            doc = "The version of Blender that `blender` is, as `major.minor` or `major.minor.patch` (e.g. `4.2.23`). Rules use this to decide which features of Blender are available.",
            mandatory = True,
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
