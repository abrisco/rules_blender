"""Utilities for working with Blender extensions.

https://docs.blender.org/manual/en/latest/advanced/extensions/index.html
"""

import re
import shutil
import subprocess
import tomllib
import zipfile
from pathlib import Path
from typing import Sequence

# The file which describes an extension.
MANIFEST_NAME = "blender_manifest.toml"

# The first version of Blender with support for extensions.
MIN_BLENDER_VERSION = (4, 2)

# The extension repository that exists in every install of Blender for
# extensions which are installed from disk. Blender loads the extensions of
# a repository from `{BLENDER_USER_EXTENSIONS}/{repository}/{id}`.
LOCAL_REPOSITORY = "user_default"

# The date given to every file of an archive. The earliest zip files support.
ZIP_DATE_TIME = (1980, 1, 1, 0, 0, 0)

_VERSION_REGEX = re.compile(r"^Blender (\d+)\.(\d+)", re.MULTILINE)


def parse_extension_id(manifest: str) -> str:
    """Read the id of an extension from the content of its manifest.

    Args:
        manifest: The content of a `blender_manifest.toml` file.

    Returns:
        The id, which is also the name of the Python module of the extension.
    """
    extension_id = tomllib.loads(manifest).get("id")
    if not isinstance(extension_id, str) or not extension_id:
        raise ValueError(f"`{MANIFEST_NAME}` does not have an `id`.")
    if not extension_id.isidentifier():
        raise ValueError(
            f"The `id` of an extension must be a valid Python identifier: {extension_id}"
        )
    return extension_id


def read_extension_id(archive: Path) -> str:
    """Read the id of a packaged extension.

    Args:
        archive: The `.zip` file of an extension.

    Returns:
        The id of the extension.
    """
    with zipfile.ZipFile(archive) as zip_file:
        try:
            manifest = zip_file.read(MANIFEST_NAME).decode("utf-8")
        except KeyError as exc:
            raise ValueError(
                f"`{archive}` is not an extension. It has no `{MANIFEST_NAME}`."
            ) from exc

    return parse_extension_id(manifest)


def write_archive(output: Path, files: Sequence[tuple[str, Path]]) -> None:
    """Write a `.zip` file whose bytes only depend on the content of its files.

    Args:
        output: The archive to write.
        files: Pairs of slash separated paths within the archive and the files
            to write at them.
    """
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for name, path in sorted(files):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zip_file.writestr(info, path.read_bytes())


def blender_version(blender: Path, env: dict[str, str]) -> tuple[int, int]:
    """Determine the version of a Blender binary.

    Args:
        blender: The path to the Blender binary.
        env: The environment to run Blender in.

    Returns:
        The major and minor version.
    """
    result = subprocess.run(
        [str(blender), "--version"],
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
    )
    match = _VERSION_REGEX.search(result.stdout)
    if not match:
        raise ValueError(f"Failed to parse the version of Blender:\n{result.stdout}")

    return int(match.group(1)), int(match.group(2))


def require_extension_support(blender: Path, env: dict[str, str]) -> None:
    """Raise an error if a Blender binary is too old to support extensions.

    Args:
        blender: The path to the Blender binary.
        env: The environment to run Blender in.
    """
    version = blender_version(blender, env)
    if version < MIN_BLENDER_VERSION:
        minimum = ".".join(str(part) for part in MIN_BLENDER_VERSION)
        raise ValueError(
            f"Extensions require Blender {minimum} or newer but the current"
            f" toolchain provides Blender {version[0]}.{version[1]}."
        )


def install_extensions(archives: Sequence[Path], extensions_dir: Path) -> list[str]:
    """Install extensions somewhere Blender will load them from.

    Args:
        archives: The `.zip` files of the extensions to install.
        extensions_dir: The directory `BLENDER_USER_EXTENSIONS` is set to.

    Returns:
        The Python modules of the extensions, as accepted by `--addons`.
    """
    modules = []
    installed: dict[str, Path] = {}
    for archive in archives:
        extension_id = read_extension_id(archive)
        if extension_id in installed:
            raise ValueError(
                f"Extensions must have unique ids but `{extension_id}` is the"
                f" id of both `{installed[extension_id]}` and `{archive}`."
            )
        installed[extension_id] = archive

        # Anything left behind by an earlier version of the extension must
        # not be loaded.
        dest = extensions_dir / LOCAL_REPOSITORY / extension_id
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)

        with zipfile.ZipFile(archive) as zip_file:
            zip_file.extractall(dest)

        modules.append(f"bl_ext.{LOCAL_REPOSITORY}.{extension_id}")

    return modules
