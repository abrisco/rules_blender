"""Rules for giving the Gazelle extension access to Blender."""

_GO_SOURCE = """\
package {package}

// blenderRlocationPath is the runfiles path of the Blender executable from the
// `@rules_blender//blender:toolchain_type` toolchain.
const blenderRlocationPath = "{rlocationpath}"
"""

def _blender_runtime_impl(ctx):
    toolchain = ctx.toolchains["@rules_blender//blender:toolchain_type"].blender

    output = ctx.actions.declare_file("{}.go".format(ctx.label.name))
    ctx.actions.write(
        output = output,
        content = _GO_SOURCE.format(
            package = ctx.attr.package,
            rlocationpath = toolchain.template_vars.variables["BLENDER_RLOCATIONPATH"],
        ),
    )

    return [DefaultInfo(
        files = depset([output]),
        runfiles = ctx.runfiles(transitive_files = toolchain.all_files),
    )]

blender_runtime = rule(
    doc = "Generates a Go source file which locates Blender in runfiles. The target must be added to both `srcs` and `data` of a `go_library`.",
    implementation = _blender_runtime_impl,
    attrs = {
        "package": attr.string(
            doc = "The name of the Go package the source file is a part of.",
            mandatory = True,
        ),
    },
    toolchains = ["@rules_blender//blender:toolchain_type"],
)
