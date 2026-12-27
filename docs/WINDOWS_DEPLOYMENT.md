# MuseBridge Studio — Windows 部署说明（阶段 6）

## 形态
双击 `MuseBridge Studio.exe` 即运行：启动器自动拉起 Python 后端（127.0.0.1 本地），
PyWebView + WebView2 打开 React 管理后台窗口，系统托盘常驻，关窗最小化到托盘，
托盘「退出」安全关闭服务与本程序创建的浏览器实例。

## 目录约定（重要）
- 安装目录：`%ProgramFiles%\MuseBridge Studio`（或用户自选），只有程序文件。
- 用户数据：`%LOCALAPPDATA%\MuseBridgeStudio`（数据库、媒体、备份、日志、
  浏览器 Profile、DPAPI 保护的主密钥、初始管理密钥文件）。
  升级只替换程序文件，绝不覆盖数据库与媒体；卸载默认保留数据，
  卸载时弹窗询问是否同时删除。
- 安装程序不包含任何 API Key；初始管理密钥首次启动在本机数据目录生成。

## 功能对照
1. 软件启动器 `desktop/launcher.py`
2. 后端自动启动（uvicorn 线程，健康检查通过才开窗）
3. 前端窗口自动打开（PyWebView/WebView2，1440×900）
4. 系统托盘（pystray）：打开/一键备份/恢复最近备份/查看日志/数据目录/检查更新/版本/退出
5. 最小化到托盘（关窗隐藏，托盘恢复）
6. 退出安全关闭（停本程序浏览器实例 → 停后端 → 释放单实例锁）
7. 后端崩溃检测（守护线程 5 秒轮询 /healthz）
8. 服务自动恢复（连续 3 次失败自动重启后端）
9. 端口冲突检测（18610 被占自动顺延并写日志）
10. 浏览器进程管理（`desktop/browser_manager.py`：独立 CDP 端口+Profile，
    停止前核对进程命令行含 Profile 路径，绝不误杀用户自己的 Chrome/Edge；
    多实例不共用 CDP 端口与 Profile）
11. 软件版本信息（`desktop/version.py` 单一来源，托盘与窗口标题显示）
12. 日志查看（托盘打开 launcher.log；后台日志中心看系统/请求日志）
13. 一键备份（托盘调用 /admin/backup）
14. 数据恢复（托盘恢复最近备份；设置页可选任意备份）
15. 软件升级（设置 update_url 后托盘检查更新：下载安装程序+SHA256 校验+静默安装；
    未配置更新源如实提示）
16. 完整卸载（Inno Setup 卸载程序，询问是否删用户数据）

## 运行依赖清单
构建机：Python 3.11+、Node 20+、Inno Setup 6。
运行机：Windows 10/11 64 位、Microsoft WebView2 Runtime（Win11 自带，
Win10 随 Edge 多数已装；安装程序会检测并提示）。
程序内含：FastAPI/uvicorn/SQLAlchemy/Alembic/cryptography、pywebview、pystray、
Pillow、React 前端构建产物。ffmpeg 为可选外部依赖（媒体缩略图；缺失时如实报错）。
版本锁定见 `backend/requirements.txt` 与 `desktop/requirements.txt`。

## 构建（Windows 构建机）
```powershell
powershell -ExecutionPolicy Bypass -File build\build.ps1
```
产出 `dist\MuseBridge Studio\MuseBridge Studio.exe`（免安装版）与
`dist\installer\MuseBridgeStudio-Setup-0.6.0.exe`（安装程序，含卸载程序）。

## 干净 Windows 环境测试清单（待真机执行）
在无 Python/Node 的干净 Win10 与 Win11 各一台：
- [ ] 安装：双击 Setup，WebView2 检测提示正确，安装完成
- [ ] 启动：双击 exe，窗口打开，初始管理密钥可登录，工作台数据正常
- [ ] 重启：关窗进托盘、托盘恢复、托盘退出后进程无残留；再次启动数据保留
- [ ] 端口冲突：先占 18610 再启动，软件自动换端口可用
- [ ] 崩溃恢复：杀后端线程模拟不可行时，改端口占用验证守护重启日志
- [ ] 备份恢复：托盘一键备份 → 改数据 → 恢复最近备份 → 数据回滚
- [ ] 升级：装新版覆盖，数据库/媒体/账号保留
- [ ] 卸载：选保留数据卸载 → 重装数据还在；选删除数据 → 数据目录消失
- [ ] DPAPI：确认数据目录出现 master.key.dpapi 且无明文主密钥

## 本机验证状态（2026-12-27，Linux 开发环境）
桌面层逻辑测试 4/4（端口冲突、单实例锁、浏览器管理不误杀、升级 SHA 校验）；
启动器无头模式真实启动后端并托管前端首页、数据目录正确生成。
Windows exe/安装程序需在 Windows 构建机用 build.ps1 产出，
干净 Windows 安装/启动/重启/卸载/数据保留测试尚未执行，不得视为已通过。
