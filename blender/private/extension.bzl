"""blender_extension"""

load(":toolchain.bzl", "TOOLCHAIN_TYPE", "resource_requirements")

BlenderExtensionInfo = provider(
    doc = "Information about a packaged [Blender extension](https://docs.blender.org/manual/en/latest/advanced/extensions/index.html).",
    fields = {
        "archive": "File: The `.zip` file of the extension, as installed with `Install from Disk`.",
    },
)

def _src_map(file):
    return "{}={}".format(file.short_path, file.path)

def _blender_extension_impl(ctx):
    blender_toolchain = ctx.toolchains[TOOLCHAIN_TYPE].blender

    archive = ctx.actions.declare_file("{}.zip".format(ctx.label.name))

    args = ctx.actions.args()
    args.add("--blender", blender_toolchain.blender)
    args.add("--blender_version", blender_toolchain.version)
    args.add_all([ctx.file.manifest], map_each = _src_map, format_each = "--manifest=%s")
    args.add_all(ctx.files.srcs, map_each = _src_map, format_each = "--src=%s")
    args.add("--output", archive)

    # All paths are passed as `File` objects or read from `File.path` in a
    # `map_each` callback so Bazel is able to rewrite them.
    execution_requirements = {"supports-path-mapping": "1"}
    execution_requirements |= resource_requirements(blender_toolchain.resources)
    if blender_toolchain.is_local:
        execution_requirements["no-remote"] = "1"

    ctx.actions.run(
        mnemonic = "BlenderExtension",
        progress_message = "BlenderExtension %{label}",
        executable = ctx.executable._builder,
        arguments = [args],
        inputs = depset([ctx.file.manifest] + ctx.files.srcs),
        tools = blender_toolchain.all_files,
        outputs = [archive],
        toolchain = TOOLCHAIN_TYPE,
        execution_requirements = execution_requirements,
    )

    return [
        DefaultInfo(
            files = depset([archive]),
            runfiles = ctx.runfiles(files = [archive]),
        ),
        BlenderExtensionInfo(
            archive = archive,
        ),
    ]

blender_extension = rule(
    doc = """\
A [Blender extension](https://docs.blender.org/manual/en/latest/advanced/extensions/index.html): \
an add-on packaged as a `.zip` file which can be installed in Blender 4.2 or newer.

```python
load("@rules_blender//blender:blender_extension.bzl", "blender_extension")
load("@rules_blender//blender:blender_test.bzl", "blender_test")

blender_extension(
    name = "asset_tools",
    srcs = glob(["asset_tools/**/*.py"]),
    manifest = "asset_tools/blender_manifest.toml",
)

# The extension is enabled in the Blender which runs the test.
blender_test(
    name = "asset_tools_test",
    blend_file = "scene.blend",
    extensions = [":asset_tools"],
    script = "asset_tools_tester.py",
)
```

The directory of `manifest` is the root of the extension and everything in `srcs`
must be within it. Unlike `blender --command extension build`, the files which are
packaged are exactly those in `srcs` and the `[build]` table of the manifest is
not consulted. The package is checked with `blender --command extension validate`.

The output is the same `.zip` file `Install from Disk` accepts. Any target with an
`extensions` attribute (e.g. `blender_export`, `blender_test` and `blender_launcher`)
runs Blender with the extension installed and enabled.

Bundled Python wheels (`wheels` in the manifest) are not supported.
""",
    implementation = _blender_extension_impl,
    attrs = {
        "manifest": attr.label(
            doc = "The `blender_manifest.toml` file of the extension.",
            allow_single_file = ["blender_manifest.toml"],
            mandatory = True,
        ),
        "srcs": attr.label_list(
            doc = "The files of the extension. An `__init__.py` file beside `manifest` is required.",
            allow_files = True,
            mandatory = True,
        ),
        "_builder": attr.label(
            cfg = "exec",
            executable = True,
            default = Label("//blender/private:extension_builder"),
        ),
    },
    provides = [BlenderExtensionInfo],
    toolchains = [TOOLCHAIN_TYPE],
)
