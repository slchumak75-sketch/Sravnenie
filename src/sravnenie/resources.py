"""Paths work from source and in PyInstaller's portable distribution."""
from pathlib import Path
import sys

EXAMPLE_NAMES = (
    "Оберег Торг октябрь 1 (1).xls",
    "Прайс ДДФ-трейд -10 ЗАМКИ 02.10.2026.xlsx",
)


def resource_root() -> Path:
    return Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parents[2]


def example_paths() -> tuple[Path, Path]:
    root = resource_root()
    folder = root / "examples" if (root / "examples").is_dir() else root
    return tuple(folder / name for name in EXAMPLE_NAMES)
