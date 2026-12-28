"""由 build/icon.png 生成 icon.ico / icon.icns（CI 打包前运行）。"""
from PIL import Image

img = Image.open("build/icon.png").convert("RGBA").resize((1024, 1024))
img.save("build/icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
try:
    img.save("build/icon.icns")
except Exception:
    pass
print("icon generated")
