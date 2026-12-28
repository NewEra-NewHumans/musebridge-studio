# PyInstaller 打包配置（在 Windows 构建机运行，产出 dist/MuseBridge Studio/）
# 用法：pyinstaller build/musebridge.spec --noconfirm
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    [os.path.join(ROOT, "desktop", "launcher.py")],
    pathex=[os.path.join(ROOT, "desktop"), os.path.join(ROOT, "backend")],
    binaries=[],
    datas=[
        # React 前端构建产物（后端同源托管）
        (os.path.join(ROOT, "frontend", "dist"), os.path.join("frontend", "dist")),
        # Alembic 迁移
        (os.path.join(ROOT, "backend", "migrations"), "migrations"),
        (os.path.join(ROOT, "backend", "alembic.ini"), "."),
        # MIT 许可证（保留原项目许可证要求；用仓库内 engine_pkg 的副本，
        # upstream/ 不入仓库，CI 干净检出时不存在）
        (os.path.join(ROOT, "backend", "app", "engine_pkg", "LICENSE"), "."),
        (os.path.join(ROOT, "build", "icon.png"), "."),
    ],
    hiddenimports=[
        "app.main", "app.config", "app.db", "app.models", "app.security", "app.services",
        "uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on",
    ] + (["webview.platforms.edgechromium", "pystray._win32"]
         if __import__("sys").platform == "win32"
         else ["webview.platforms.cocoa", "pystray._darwin"]
         if __import__("sys").platform == "darwin" else []),
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="MuseBridge Studio",
    debug=False,
    strip=False,
    upx=False,
    console=False,  # 桌面软件无控制台窗口
    icon=os.path.join(ROOT, "build", "icon.ico") if os.path.exists(
        os.path.join(ROOT, "build", "icon.ico")) else None,
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False,
    name="MuseBridge Studio",
)
import sys
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="MuseBridge Studio.app",
        bundle_identifier="com.newera.musebridgestudio",
        icon=os.path.join(ROOT, "build", "icon.icns"),
        info_plist={
            "CFBundleName": "MuseBridge Studio",
            "CFBundleDisplayName": "MuseBridge Studio",
            "CFBundleShortVersionString": "0.7.2",
            "NSHighResolutionCapable": True,
        },
    )
