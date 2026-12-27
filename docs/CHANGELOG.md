# MuseBridge Studio 更新日志

## 0.6.0（2026-12-27）阶段 6–7
- Windows 桌面层：启动器、托盘、后端守护自动恢复、端口冲突检测、
  浏览器隔离管理、升级 SHA 校验；PyInstaller + Inno Setup 构建脚本。
- 安全验收测试补齐（未授权/穿越/上传/脱敏/密钥泄露），总测试 28/28。
- 验收结论：不予正式发布（引擎未接入、Windows 包未构建真机测）。

## 0.5.0 阶段 5
- 统一 AI API 兼容接口全套、API 管理、媒体缩略图与自动保存、API 测试器升级。

## 0.3.0 阶段 3
- 全新 React 深色管理后台 13 页，中英切换，全部接真实后端。

## 0.2.0 阶段 2
- FastAPI + SQLAlchemy + Alembic + SQLite 16 表，加密与权限分离，备份恢复。

## 阶段 0
- 原项目 muse2api（main @ 05343edb，v1.6.20，MIT）完整源码审计 6 份文档。

## 0.7.0 阶段 4（生成引擎接入）
- 原项目 engine/cdp/proxy 整合进 backend/app/engine_pkg（MIT 保留，相对导入适配，
  Cookie 策略函数抽出）；生成 Worker 账号轮询、失败换号、进度/部分文本落库、
  成片自动登记媒体中心；同步 Chat/Responses/Messages/Images 接口等待真实结果，
  SSE 流式增量；无账号如实 503/任务失败。测试 31/31（假引擎编排链路）。
- 真实 muse.ai 生成仍需真实账号+Chromium 真机验收。
