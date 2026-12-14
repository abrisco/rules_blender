# generated_files

`scene.blend` links `baked/crate.blend` and uses the image `baked/label.png`.
Neither exists in the source tree as both are outputs of other rules.

- The generated image is added to `data`.
- The generated `.blend` file is resolved to the `blender_library` that was
  written for it by hand. That rule is left as it is, since a file which does
  not exist cannot be inspected.
