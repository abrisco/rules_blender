"""Utilities for inspecting the Python interpreter bundled with Blender."""

def blender_python_version(*, resources_dir):
    """Detect the version of the Python interpreter in a Blender archive.

    This is expected to be called from the `BUILD` file at the root of an
    extracted Blender archive.

    Args:
        resources_dir (str): The versioned directory of Blender resources
            relative to the root of the archive. E.g. `5.3` or
            `Blender.app/Contents/Resources/5.3`.

    Returns:
        str: The `major.minor` version (e.g. `3.13`) or an empty string if the
            version could not be determined.
    """

    # Linux and MacOS: `{resources_dir}/python/lib/python3.13`
    for path in native.glob(
        ["{}/python/lib/python3.*".format(resources_dir)],
        exclude_directories = 0,
        allow_empty = True,
    ):
        version = path.rpartition("/")[2][len("python"):]
        if version.replace(".", "").isdigit():
            return version

    # Windows: `python313.dll`
    for path in native.glob(["python3*.dll"], allow_empty = True):
        minor = path[len("python3"):-len(".dll")]
        if minor.isdigit():
            return "3.{}".format(minor)

    return ""
