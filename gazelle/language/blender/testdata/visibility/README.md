# visibility

`world/world.blend` links `level.blend`, which links `props/crate.blend`.

- The existing rule for `props/crate.blend` is not visible to `//`, so `//` is
  added to the visibility it already has.
- The new rule for `level.blend` is given no visibility as `//world` can see it
  through the `default_visibility` of the package.
- The new rule for `world/world.blend` is given no visibility as nothing links
  to it.
