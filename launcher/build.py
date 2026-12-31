"""Rebuild LIBERATOR+.exe and its icon: .venv\\Scripts\\python launcher\\build.py (uses the C# compiler built into Windows)."""
import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ICO = ROOT / "liberator" / "web" / "liberator.ico"
WIN = Path(os.environ["WINDIR"])

img = Image.new("RGB", (256, 256), "black")
d = ImageDraw.Draw(img)
d.text((104, 128), "L", font=ImageFont.truetype(str(WIN / "Fonts" / "courbd.ttf"), 250), fill="white", anchor="mm")
d.rectangle((186, 62, 222, 204), fill="white")  # the typing caret from the interface
img.save(ICO, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])

subprocess.run([str(WIN / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"), "/nologo", "/target:winexe", "/optimize",
                f"/win32icon:{ICO}", "/r:System.Windows.Forms.dll", f"/out:{ROOT / 'LIBERATOR+.exe'}",
                str(ROOT / "launcher" / "launcher.cs")], check=True)
print("built", ROOT / "LIBERATOR+.exe")
