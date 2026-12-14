"""blender_export"""

load("@bazel_skylib//rules:common_settings.bzl", "BuildSettingInfo")
load("@rules_venv//python:py_info.bzl", "PyInfo")
load("@rules_venv//python/venv:defs.bzl", "py_venv_common")
load(":library.bzl", "BlendInfo")
load(":toolchain.bzl", "TOOLCHAIN_TYPE")

BlenderScriptInfo = provider(
    doc = "A provider encompasing additional metadata about a Blender python script.",
    fields = {
        "main": "File: The path to the `main` source of a Blender script.",
    },
)

def _blender_script_main_finder_aspect_impl(target, ctx):
    if PyInfo not in target:
        return []

    main = getattr(ctx.rule.file, "main")
    srcs = getattr(ctx.rule.files, "srcs")
    if main:
        if main not in srcs:
            fail("`main` was not found in `srcs`. Please add `{}` to `srcs` for {}".format(
                main.path,
                ctx.label,
            ))
    elif len(srcs) == 1:
        main = srcs[0]
    else:
        for src in srcs:
            basename = src.basename[:-len(".py")]
            if basename == target.label.name:
                main = src

                # Accept the first candidate as `main`
                break

    if not main:
        fail("Failed to find `main` for {}".format(
            target.label,
        ))

    return [BlenderScriptInfo(
        main = main,
    )]

_blender_script_main_finder_aspect = aspect(
    doc = "An aspect accompanying `blender_export` to locate `main` for the `script` attribute.",
    implementation = _blender_script_main_finder_aspect_impl,
)

def _generate_process_wrapper(*, ctx, blender_toolchain, script_info, is_test = False):
    venv_toolchain = py_venv_common.get_toolchain(ctx, cfg = "exec")

    process_wrapper_main = ctx.attr._process_wrapper[BlenderScriptInfo].main

    # process_wrapper_main = script_info.main
    deps = [ctx.attr._process_wrapper]
    srcs = [process_wrapper_main]
    if script_info.target:
        deps.append(script_info.target)
    else:
        srcs.append(script_info.main)

    dep_info = py_venv_common.create_dep_info(
        ctx = ctx,
        deps = deps,
    )

    py_info = py_venv_common.create_py_info(
        ctx = ctx,
        imports = [],
        srcs = srcs,
        dep_info = dep_info,
    )

    executable, runfiles = py_venv_common.create_venv_entrypoint(
        ctx = ctx,
        venv_toolchain = venv_toolchain,
        py_info = py_info,
        main = process_wrapper_main,
        runfiles = dep_info.runfiles.merge(ctx.runfiles(transitive_files = blender_toolchain.all_files)),
        use_runfiles_in_entrypoint = True if is_test else False,
        force_runfiles = False if is_test else True,
    )

    return executable, runfiles

def _blend_inputs(ctx):
    """Collect every file the `.blend` file of a target is allowed to refer to.

    Args:
        ctx (ctx): The rule's context object.

    Returns:
        depset: The `.blend` file and everything declared alongside it.
    """
    transitive = []
    if BlendInfo in ctx.attr.blend_file:
        info = ctx.attr.blend_file[BlendInfo]
        transitive.extend([info.transitive_blend_files, info.transitive_data])

    return depset([ctx.file.blend_file] + ctx.files.data, transitive = transitive)

def _declared_input(file):
    return "{}\t{}".format(file.short_path, file.path)

def _write_declared_inputs(*, ctx, blend_inputs):
    """Write a file listing everything a `.blend` file is allowed to refer to.

    The process wrapper stages each file at its runfiles path so that source
    files and generated files can refer to one another by relative path.

    Args:
        ctx (ctx): The rule's context object.
        blend_inputs (depset): See `_blend_inputs`.

    Returns:
        File: The file, with one `short_path<TAB>path` pair per line.
    """
    output = ctx.actions.declare_file("{}.blend_inputs.txt".format(ctx.label.name))
    args = ctx.actions.args()
    args.set_param_file_format("multiline")
    args.add_all(blend_inputs, map_each = _declared_input, expand_directories = False)
    ctx.actions.write(output, args)
    return output

def _output_map(value):
    key, file = value
    return "--output={}:{}".format(key, file.path)

def _get_script_attr(ctx):
    if BlenderScriptInfo in ctx.attr.script:
        return struct(
            main = ctx.attr.script[BlenderScriptInfo].main,
            target = ctx.attr.script,
        )

    files = ctx.files.script
    if len(files) != 1:
        fail("in script attribute of {rule} rule {export_label}: '{script_label}' must produce a single file".format(
            rule = ctx.rule.name,
            export_label = ctx.label,
            script_label = ctx.attr.script.label,
        ))

    return struct(
        main = files[0],
        target = None,
    )

def _run_export(*, ctx, script_info, output_map, export_args):
    """Register a `BlenderExport` action.

    Args:
        ctx (ctx): The rule's context object.
        script_info (struct): The script to run. See `_get_script_attr`.
        output_map (dict): A mapping of unique keys to declared output `File`s.
        export_args (list): Arguments (strings) to pass to the script.

    Returns:
        list: The providers for an export rule.
    """
    blender_toolchain = ctx.toolchains[TOOLCHAIN_TYPE].blender

    if not output_map:
        fail("Some form of output must be provided. Please update {}".format(
            ctx.label,
        ))

    blend_inputs = _blend_inputs(ctx)
    declared_inputs = _write_declared_inputs(ctx = ctx, blend_inputs = blend_inputs)

    args = ctx.actions.args()
    args.add("--blender", blender_toolchain.blender)
    args.add("--blend_file", ctx.file.blend_file.short_path)
    args.add("--workspace_name", ctx.workspace_name)
    args.add("--main", script_info.main)
    args.add("--python_version", blender_toolchain.python_version)
    args.add("--declared_inputs", declared_inputs)
    args.add("--strict_deps", ctx.attr._strict_deps[BuildSettingInfo].value)
    args.add("--absolute_paths", ctx.attr._absolute_paths[BuildSettingInfo].value)
    args.add_all(output_map.items(), map_each = _output_map)
    args.add("--export_args", json.encode(export_args))

    execution_requirements = {}
    if blender_toolchain.is_local:
        execution_requirements["no-remote"] = "1"

    executable, runfiles = _generate_process_wrapper(
        ctx = ctx,
        script_info = script_info,
        blender_toolchain = blender_toolchain,
    )

    outputs = list(output_map.values())

    ctx.actions.run(
        mnemonic = "BlenderExport",
        executable = executable,
        arguments = [args],
        outputs = outputs,
        inputs = depset([declared_inputs], transitive = [blend_inputs]),
        tools = runfiles.files,
        execution_requirements = execution_requirements,
    )

    output_groups = {
        "blender_export_{}".format(key): depset([out])
        for (key, out) in output_map.items()
    }

    return [
        DefaultInfo(
            files = depset(outputs),
            runfiles = ctx.runfiles(files = outputs),
        ),
        OutputGroupInfo(
            **output_groups
        ),
    ]

def _blender_export_impl(ctx):
    output_map = {}

    for collection, constructor in [(ctx.attr.outs, ctx.actions.declare_file), (ctx.attr.out_dirs, ctx.actions.declare_directory)]:
        for file, key in collection.items():
            if ":" in key:
                fail("`:` is an illegal character in key: `{}`".format(key))
            if key in output_map:
                fail("Duplicate key detected. Output files and directories must have unique keys: {}".format(
                    key,
                ))
            output_map[key] = constructor(file)

    # Scripts receive `args` as a flat list of alternating keys and values.
    export_args = []
    for key, value in ctx.attr.args.items():
        export_args.extend([key, value])

    return _run_export(
        ctx = ctx,
        script_info = _get_script_attr(ctx),
        output_map = output_map,
        export_args = export_args,
    )

_BASE_ATTRS = {
    "blend_file": attr.label(
        doc = "The `.blend` file to load. Either a file (source or generated) or a `blender_library`, which also provides the files the `.blend` file refers to.",
        allow_single_file = [".blend"],
        mandatory = True,
    ),
    "data": attr.label_list(
        doc = "Additional files the `.blend` file refers to (e.g. image textures or other `.blend` files it links to).",
        allow_files = True,
    ),
    "_absolute_paths": attr.label(
        default = Label("//blender/settings:absolute_paths"),
    ),
    "_process_wrapper": attr.label(
        cfg = "exec",
        executable = True,
        aspects = [_blender_script_main_finder_aspect],
        default = Label("//blender/private:export_process_wrapper"),
    ),
    "_strict_deps": attr.label(
        default = Label("//blender/settings:strict_deps"),
    ),
} | py_venv_common.create_venv_attrs()

_COMMON_ATTRS = _BASE_ATTRS | {
    "script": attr.label(
        doc = "The script to run within Blender. Either a `.py` file or a `py_binary` whose `deps` the script is able to import.",
        cfg = "exec",
        aspects = [_blender_script_main_finder_aspect],
        executable = True,
        allow_files = [".py"],
        mandatory = True,
    ),
}

_SCRIPT_DOC = """\
### Scripts

`script` is either a single `.py` file or a `py_binary`. With a `py_binary`, the
other `srcs` and the `deps` of the binary can be imported by the script.

```python
load("@rules_blender//blender:{rule}.bzl", "{rule}")
load("@rules_venv//python:py_binary.bzl", "py_binary")

py_binary(
    name = "{script}",
    srcs = ["{script}.py"],
    deps = [
        ":my_library",
        "@rules_blender//blender:current_bpy",
    ],
)

{rule}(
    name = "{name}",
{attrs}    blend_file = "hero.blend",
    script = ":{script}",
)
```

Scripts always run in the Python interpreter that's bundled with Blender, not the
one from the registered Python toolchain. The version of that interpreter is
available from `BlenderToolchainInfo.python_version` and the `BLENDER_PYTHON_VERSION`
make variable. Dependencies need to be compatible with it: pure Python packages
work with any version but packages with compiled extension modules must be built
for the same version of Python.
"""

blender_export = rule(
    doc = """\
A Bazel rule for exporting scenes from a `.blend` file.

""" + _SCRIPT_DOC.format(
        rule = "blender_export",
        name = "hero",
        script = "exporter",
        attrs = "    outs = {\"hero.bin\": \"bin\"},\n",
    ),
    implementation = _blender_export_impl,
    attrs = _COMMON_ATTRS | {
        "args": attr.string_dict(
            doc = "Any additional arguments to provide to the export script. These are passed as a flat list of alternating keys and values.",
        ),
        "out_dirs": attr.string_dict(
            doc = "Output directories produced by this target.",
        ),
        "outs": attr.string_dict(
            doc = "Output files produced by this target.",
        ),
    },
    toolchains = [
        TOOLCHAIN_TYPE,
    ],
)

def _rlocationpath(file, workspace_name):
    if file.short_path.startswith("../"):
        return file.short_path[len("../"):]

    return "{}/{}".format(workspace_name, file.short_path)

def _blender_test_impl(ctx):
    blender_toolchain = ctx.toolchains[TOOLCHAIN_TYPE].blender

    script_info = _get_script_attr(ctx)

    args = ctx.actions.args()
    args.set_param_file_format("multiline")
    args.add("--blender", _rlocationpath(blender_toolchain.blender, ctx.workspace_name))
    args.add("--blend_file", ctx.file.blend_file.short_path)
    args.add("--workspace_name", ctx.workspace_name)
    blend_inputs = _blend_inputs(ctx)
    declared_inputs = _write_declared_inputs(ctx = ctx, blend_inputs = blend_inputs)

    args.add("--main", _rlocationpath(script_info.main, ctx.workspace_name))
    args.add("--python_version", blender_toolchain.python_version)
    args.add("--declared_inputs", _rlocationpath(declared_inputs, ctx.workspace_name))
    args.add("--strict_deps", ctx.attr._strict_deps[BuildSettingInfo].value)
    args.add("--absolute_paths", ctx.attr._absolute_paths[BuildSettingInfo].value)
    args.add("--export_args", json.encode(ctx.attr.args))

    args_file = ctx.actions.declare_file("{}.args.txt".format(ctx.label.name))
    ctx.actions.write(args_file, args)

    execution_requirements = {}
    if blender_toolchain.is_local:
        execution_requirements["no-remote"] = "1"

    executable, runfiles = _generate_process_wrapper(
        ctx = ctx,
        blender_toolchain = blender_toolchain,
        script_info = script_info,
        is_test = True,
    )

    transitive_files = [depset([args_file, declared_inputs]), blend_inputs]
    for target in ctx.attr.data + [ctx.attr.blend_file]:
        if DefaultInfo in target:
            transitive_files.append(target[DefaultInfo].files)
            runfiles = runfiles.merge(target[DefaultInfo].default_runfiles)

    return [
        DefaultInfo(
            executable = executable,
            runfiles = runfiles.merge(ctx.runfiles(
                transitive_files = depset(transitive = transitive_files),
            )),
        ),
        RunEnvironmentInfo(
            environment = {
                "RULES_BLENDER_TEST_ARGS_FILE": _rlocationpath(args_file, ctx.workspace_name),
            },
        ),
    ]

blender_test = rule(
    doc = """\
A Bazel test rule for performing checks on a `.blend` file.

""" + _SCRIPT_DOC.format(
        rule = "blender_test",
        name = "hero_test",
        script = "hero_tester",
        attrs = "",
    ),
    implementation = _blender_test_impl,
    attrs = _COMMON_ATTRS,
    toolchains = [
        TOOLCHAIN_TYPE,
        py_venv_common.TOOLCHAIN_TYPE,
    ],
    test = True,
)

blender_common = struct(
    BASE_ATTRS = _BASE_ATTRS,
    run_export = _run_export,
)
