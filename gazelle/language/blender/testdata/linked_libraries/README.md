# linked_libraries

`world/world.blend` links `level.blend`, which links `props/crate.blend`, which
uses the image `props/textures/checker.png`.

- A `blender_library` is generated for each `.blend` file with only the files
  it refers to directly.
- The existing rule for `props/crate.blend` keeps its name and visibility.
- Rules are only made visible to packages with a `.blend` file that links to
  them: `level` to `//world` and nothing for `world`. The existing rule for
  `props/crate.blend` is already visible to `//` so is left alone.
- The rule for `props/removed.blend`, which does not exist, is removed.
