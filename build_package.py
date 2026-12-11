"""Build the zip that KiCad's "Install from File..." accepts: python build_package.py"""

import os
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "dist", "souk.zip")

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.write(os.path.join(HERE, "metadata.json"), "metadata.json")
    for folder in ("plugins", "plugins/fonts", "resources"):
        for name in sorted(os.listdir(os.path.join(HERE, folder))):
            if name.endswith((".py", ".png", ".ttf", ".txt")):
                archive.write(os.path.join(HERE, folder, name), folder + "/" + name)
print(OUT)
