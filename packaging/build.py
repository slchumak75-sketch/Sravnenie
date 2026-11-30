"""Build a standalone Windows x64 EXE with both original examples embedded."""
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sravnenie.resources import EXAMPLE_NAMES


def build():
    assets = ROOT / "build" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    icon = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((6, 6, 250, 250), radius=54, fill="#176c5b")
    for y in (55, 146):
        draw.rounded_rectangle((43, y, 213, y + 58), radius=9, fill="#ffffff")
        draw.line((55, y + 22, 201, y + 22), fill="#bfd8d0", width=3)
        for x in (94, 149):
            draw.line((x, y + 7, x, y + 51), fill="#bfd8d0", width=3)
    draw.polygon([(116, 119), (140, 119), (128, 137)], fill="#f3d477")
    path = assets / "app.ico"
    icon.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    command = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "Sravnenie", "--paths", str(ROOT / "src"), "--icon", str(path),
        "--exclude-module", "PySide6.QtWebEngineCore", "--exclude-module", "PySide6.QtQml",
        "--exclude-module", "tkinter", "--exclude-module", "pytest",
    ]
    for name in EXAMPLE_NAMES:
        source = ROOT / name
        if not source.is_file():
            raise FileNotFoundError(source)
        command.extend(["--add-data", f"{source}:examples"])
    command.append(str(ROOT / "packaging" / "launcher.py"))
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    build()
