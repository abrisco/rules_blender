"""A library for scripts in this package to depend on."""

from typing import Any, Iterable


def sorted_names(items: Iterable[Any]) -> list[str]:
    """Collect the sorted names of Blender data-blocks."""
    return sorted(item.name for item in items)
