"""Ensure `blender_render` produces the images it was asked for."""

import os
import platform
import struct
import unittest
import zlib
from pathlib import Path
from typing import NamedTuple

from python.runfiles import Runfiles

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_COLOR_TYPE_RGB = 2
PNG_COLOR_TYPE_RGBA = 6

# The markers of the JPEG segments which contain the size of the image.
JPEG_START_OF_FRAME = (0xC0, 0xC1, 0xC2)


class Png(NamedTuple):
    """The parts of a PNG file tests are interested in."""

    width: int
    height: int
    color_type: int

    # The keys and values of every text chunk in the file.
    text: dict[str, str]

    # The filtered scanlines of the image.
    data: bytes


def rlocation(runfiles: Runfiles, rlocationpath: str) -> Path:
    """Look up a runfile and ensure the file exists

    Args:
        runfiles: The runfiles object
        rlocationpath: The runfile key

    Returns:
        The requested runifle.
    """
    # TODO: https://github.com/periareon/rules_venv/issues/37
    source_repo = None
    if platform.system() == "Windows":
        source_repo = ""
    runfile = runfiles.Rlocation(rlocationpath, source_repo)
    if not runfile:
        raise FileNotFoundError(f"Failed to find runfile: {rlocationpath}")
    path = Path(runfile)
    if not path.exists():
        raise FileNotFoundError(f"Runfile does not exist: ({rlocationpath}) {path}")
    return path


def read_png(path: Path) -> Png:
    """Parse a PNG file.

    Args:
        path: The file to parse.

    Returns:
        The parsed file.
    """
    content = path.read_bytes()
    if not content.startswith(PNG_SIGNATURE):
        raise ValueError(f"Not a PNG file: {path}")

    width = height = color_type = 0
    text = {}
    data = b""
    offset = len(PNG_SIGNATURE)
    while offset < len(content):
        (length,) = struct.unpack(">I", content[offset : offset + 4])
        name = content[offset + 4 : offset + 8].decode("ascii")
        body = content[offset + 8 : offset + 8 + length]
        offset += length + 12
        if name == "tEXt":
            key, _, value = body.partition(b"\x00")
            text[key.decode("latin-1")] = value.decode("latin-1")
        elif name == "IHDR":
            width, height, _, color_type = struct.unpack(">IIBB", body[:10])
        elif name == "IDAT":
            data += body

    return Png(width, height, color_type, text, zlib.decompress(data))


def read_jpeg_size(path: Path) -> tuple[int, int]:
    """Read the size of a JPEG file.

    Args:
        path: The file to read.

    Returns:
        The width and height of the image.
    """
    content = path.read_bytes()
    if not content.startswith(b"\xff\xd8"):
        raise ValueError(f"Not a JPEG file: {path}")

    offset = 2
    while offset < len(content):
        marker, length = struct.unpack(">xBH", content[offset : offset + 4])
        if marker in JPEG_START_OF_FRAME:
            height, width = struct.unpack(">HH", content[offset + 5 : offset + 9])
            return width, height
        offset += length + 2

    raise ValueError(f"No frame found in: {path}")


class RenderTests(unittest.TestCase):
    """Test cases for `blender_render`."""

    def setUp(self) -> None:
        runfiles = Runfiles.Create()
        if not runfiles:
            raise EnvironmentError("Failed to locate runfiles.")
        self.runfiles = runfiles

    def _output(self, env: str) -> Path:
        return rlocation(self.runfiles, os.environ[env])

    def test_png(self) -> None:
        """Test the default format and that the size is what was requested."""
        output = self._output("CUBE")
        self.assertEqual("cube.png", output.name)
        png = read_png(output)
        self.assertEqual((64, 48), (png.width, png.height))

        # The image is of something more than a single color.
        self.assertGreater(len(set(png.data)), 16)

    def test_metadata(self) -> None:
        """Test that nothing which changes between builds is in the image."""
        png = read_png(self._output("CUBE"))
        self.assertEqual(
            {
                "cycles.ViewLayer.render_time": "00:00.00",
                "cycles.ViewLayer.samples": "4",
                "cycles.ViewLayer.synchronization_time": "00:00.00",
                "cycles.ViewLayer.total_time": "00:00.00",
            },
            png.text,
        )

    def test_transparent(self) -> None:
        """Test that a transparent background results in an alpha channel."""
        png = read_png(self._output("CUBE_TRANSPARENT"))
        self.assertEqual((64, 48), (png.width, png.height))
        self.assertEqual(PNG_COLOR_TYPE_RGBA, png.color_type)

        # Each scanline is a filter byte followed by RGBA pixels. The first
        # pixel is of nothing but the background.
        self.assertEqual(b"\x00\x00\x00\x00", png.data[1:5])
        opaque = read_png(self._output("CUBE"))
        self.assertEqual(0xFF, opaque.data[4])

    def test_frames(self) -> None:
        """Test that an image is produced for each frame."""
        outputs = [
            rlocation(self.runfiles, path)
            for path in os.environ["CUBE_FRAMES"].split(" ")
        ]
        self.assertEqual(
            ["animation_0001.png", "animation_0012.png"],
            sorted(path.name for path in outputs),
        )
        for output in outputs:
            png = read_png(output)
            self.assertEqual((64, 48), (png.width, png.height))

    def test_settings(self) -> None:
        """Test that arbitrary properties of the scene can be set."""
        output = self._output("CUBE_SETTINGS")
        self.assertEqual("cube_settings.jpg", output.name)
        self.assertEqual((32, 16), read_jpeg_size(output))

    def test_exr(self) -> None:
        """Test that OpenEXR files are produced."""
        output = self._output("CUBE_EXR")
        self.assertEqual("cube_exr.exr", output.name)
        self.assertEqual(b"\x76\x2f\x31\x01", output.read_bytes()[:4])


if __name__ == "__main__":
    unittest.main()
