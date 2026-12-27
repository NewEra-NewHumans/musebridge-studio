# MuseBridge Studio

Windows / macOS AI 生成工作台，基于开源项目
[czg86389-hub/muse2api](https://github.com/czg86389-hub/muse2api)（MIT）二次开发。

功能：AI 对话 / 生图 / 生视频（账号池轮询、失败换号）、统一 AI API
（OpenAI / Responses / Anthropic 兼容接口）、账号与代理管理、任务中心、
媒体中心、API 管理与测试、深色管理后台（简体中文 / English）。

## 下载（四种包）
- Windows 安装版：`MuseBridgeStudio-vX.Y.Z-windows-setup.exe`
- Windows 免安装版：`MuseBridgeStudio-vX.Y.Z-windows-portable.zip`（解压双击 exe）
- macOS 安装版：`MuseBridgeStudio-vX.Y.Z-macos-setup.dmg`（拖入 Applications，未签名首次右键→打开）
- macOS 免安装版：`MuseBridgeStudio-vX.Y.Z-macos-portable.zip`

首次启动初始管理密钥在用户数据目录 `INITIAL_ADMIN_KEY.txt`。
用户数据不在安装目录，升级不覆盖数据库与媒体。

## 开发
后端 `backend/`（FastAPI + SQLAlchemy + SQLite）、前端 `frontend/`
（React + TypeScript + Tailwind）、桌面层 `desktop/`（PyWebView + 托盘）、
构建 `build/` 与 GitHub Actions 四包发布。详见 `docs/`。
