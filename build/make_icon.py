"""生成 MuseBridge Studio 图标（深色底+绿色桥拱+M 桥墩），CI 打包前运行。"""
from PIL import Image, ImageDraw

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([32, 32, S - 32, S - 32], radius=220, fill=(11, 15, 23, 255))
d.arc([150, 240, 874, 880], start=180, end=360, fill=(34, 197, 94, 255), width=64)
d.line([120, 560, 904, 560], fill=(34, 197, 94, 255), width=56)
for x in (250, 774):
    d.line([x, 560, x, 820], fill=(226, 232, 240, 255), width=56)
d.line([250, 580, 512, 780], fill=(226, 232, 240, 255), width=50)
d.line([774, 580, 512, 780], fill=(226, 232, 240, 255), width=50)
d.ellipse([462, 285, 562, 385], fill=(74, 222, 128, 255))
img.save("build/icon.png")
img.save("build/icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
try:
    img.save("build/icon.icns")
except Exception:
    pass
print("icon generated")
