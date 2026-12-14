# gazelle_blender

A [Gazelle](https://github.com/bazel-contrib/bazel-gazelle) extension which
generates [blender_library](https://abrisco.github.io/rules_blender/rules/blender_library.html)
targets for `.blend` files.

Each `.blend` file is opened in Blender (the one provided by the `rules_blender`
toolchain) to find the files it refers to:

- `.blend` files it links to become `deps` on the `blender_library` of that file.
- Any other file, such as an image texture, becomes `data`.

Running Gazelle after saving changes in Blender keeps `BUILD` files up to date.

## Setup

```python
bazel_dep(name = "gazelle", version = "0.55.0")
bazel_dep(name = "gazelle_blender", version = "0.0.5")
bazel_dep(name = "rules_blender", version = "0.0.5")
```

```python
load("@gazelle//:def.bzl", "gazelle", "gazelle_binary")

gazelle_binary(
    name = "gazelle_bin",
    languages = ["@gazelle_blender//language/blender"],
)

gazelle(
    name = "gazelle",
    gazelle = ":gazelle_bin",
)
```

```
bazel run //:gazelle
```

## Behavior

- One `blender_library` is generated per `.blend` file, named after the file.
  Existing rules are matched by `blend_file` so their name can be changed freely.
- Rules are removed when their `.blend` file no longer exists.
- Only files that a `.blend` file refers to directly are added. Files referred
  to by a linked `.blend` file belong to the rule for that file.
- The version of Blender used is set by `@rules_blender//blender/settings:version`.
  It must be able to open every `.blend` file in the repository.

### Visibility

Rules are generated without `visibility` so they are only as visible as the
`default_visibility` of their package allows. `visibility` is otherwise yours to
set and is never narrowed or removed.

The one change Gazelle makes is when a `.blend` file links to a `.blend` file
in another package whose `blender_library` it would not be able to see. The
package of the file doing the linking, and only that package, is added:

```python
blender_library(
    name = "crate",
    blend_file = "crate.blend",
    # Added because `//levels/level.blend` links to `crate.blend`.
    visibility = ["//levels:__pkg__"],
)
```

Entries are not removed when a link goes away. Add a `# keep` comment to a rule
to stop Gazelle from changing it at all.

### Generated files

A `.blend` file can refer to files that are outputs of other rules.

- A generated file that is not a `.blend` file is added to `data` when it is
  named by the `out` or `outs` attribute of a rule in a package Gazelle visits.
- A generated `.blend` file cannot be opened by Gazelle, so a `blender_library`
  for it must be written by hand, with `blend_file` set to the name of the
  generated file. Files that link to it then find that rule, and Gazelle never
  modifies or removes it.

A message is logged, and the reference skipped, when a `.blend` file:

- refers to a file that neither exists nor is the output of a rule, or is
  outside of the repository.
- refers to a directory (e.g. a cache), the contents of which must be added to
  `data` by hand with a `# keep` comment.

Gazelle fails, without writing any `BUILD` files, when a `.blend` file is a Git
LFS pointer whose content has not been downloaded (see `git lfs pull`).

Set `GAZELLE_BLENDER_DEBUG=1` to see the output of Blender.
