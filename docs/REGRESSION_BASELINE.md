# MuseBridge Studio 阶段 0：版本与回归基线

> 本文件记录原项目基线与测试状态。未运行任何上游代码前，测试结果一律记为「未运行」，不伪造通过。

## 版本基线

| 项 | 值 |
|---|---|
| 仓库 | https://github.com/czg86389-hub/muse2api |
| 分支 | main（origin/HEAD -> origin/main） |
| Commit SHA | 05343edb9cc556b00d2018c1ad539d434cac4ec6 |
| Commit 时间/说明 | 2026-12-25 15:57:10 -0800，docs: remove external product promotional sections |
| 原始版本号 | version.json 1.6.20（updated_at 2026-12-23）；注意 FastAPI version 写死 1.6.12 不一致 |
| 扩展版本 | 1.0.3（extension/manifest.json）；油猴脚本 1.1.2 |
| Python 要求 | 3.10+（README）；Docker python:3.11-slim-bookworm；无 requires-python 声明 |
| 依赖 | fastapi>=0.115、uvicorn[standard]>=0.32、pydantic>=2.9、requests>=2.32、websocket-client>=1.8、python-multipart>=0.0.9；系统依赖 Chromium/ffmpeg/git/中文字体 |
| 许可证 | MIT，Copyright (c) 2026 MUSE2API Authors；二次开发保留版权与许可声明 |
| 文件规模 | 112 个文件约 3.1MB；app.py 约 3872 行、engine.py 约 3158 行、admin.html 约 3619 行（构建产物） |
| 审计日期 | 2026-12-27（静态阅读，未修改 upstream） |

## 已有测试清单（54 个：52 py + 2 mjs）

分类口径：离线=mock/静态/ASGI/本地 fixture，不需真实账号与外网；需浏览器=需本机 Chromium fixture；需工具=ffmpeg/node。静态阅读未发现任一测试需要真实 Muse 账号或真实外网。

### 需真实 Chromium（5）
test_admin_layout.py（另需 ffmpeg）、test_composer_send_browser.py、test_full_image_viewer.py、test_media_selection.py、test_reference_upload_browser.py

### 需 ffmpeg（3，含上行重叠）
test_admin_layout.py、test_image_inline_budget.py、test_media_thumbnails.py

### 需 node（3）
test_admin_api_error_messages.mjs、test_extension_cookie_store.mjs、test_muse_video_delivery.py

### 离线（其余 44 个文件）
test_account_proxy.py（本地代理 fixture，含可选 --browser）、test_account_proxy_routing.py、test_admin_base_url.py、test_anthropic_messages.py、test_async_images.py、test_browser_context_downloads.py、test_busy_retry.py、test_chat_vision.py、test_concurrency.py、test_cookie_requirements.py、test_delivery_and_claim_retry.py、test_estimated_usage.py、test_extension_upgrade_notice.py、test_extension_zip.py、test_generation_queue.py、test_keepalive_scheduling.py、test_key_persistence.py、test_media_delete.py、test_muse_v2_models.py、test_onetap_renewal.py、test_process_reaping.py、test_proxy_status_receipt.py、test_proxy_url_import.py、test_quota_account_binding.py、test_quota_localization.py、test_ref_image_safety.py、test_reference_limits.py、test_reference_media.py、test_reference_media_hardening.py、test_refusal_rotation.py、test_release_integration.py、test_session_cookie_rotation.py、test_session_health.py、test_session_only_import.py、test_socks_proxy.py、test_version_reporting.py、test_video_content_endpoint.py、test_video_hedge.py、test_video_in_progress_and_failover.py、test_video_late_attachment.py、test_video_rolling_cooldown.py、test_video_status_bubble.py、test_vm_wait.py、test_wake_confirmation.py

覆盖面：代理/路由/状态回执、Anthropic 与异步图片接口、并发与队列、Cookie 要求与轮换、One-Tap 续签、额度绑定/多语言/冷却、参考素材安全/限制/硬化、拒答不换号、过载重试、视频交付/迟到附件/对冲/故障转移、媒体删除/缩略图、扩展存储区/升级提示/zip、版本报告、进程回收、VM 等待/唤醒确认。

注意：个别测试（test_concurrency.py、test_extension_zip.py 等）头部直接 import app 未隔离临时目录，运行前必须隔离 HOME/数据目录，以免触碰真实数据或触发启动副作用。许多测试为脚本式断言而非 pytest 组织。

## 测试运行状态

| 类别 | 状态 |
|---|---|
| 离线测试 | **未运行**。拉取的第三方源码触发执行风险检查，运行测试属于执行第三方代码，已请用户明确确认后在隔离环境运行（不用真实账号、隔离 HOME）。确认前不运行、不声称通过 |
| 需 Chromium/ffmpeg/node 测试 | 未运行（同上，且需准备对应环境） |
| 真实账号测试 | 未运行且原项目无此类测试。真实生成（文生图/图生图/多参考/文生视频/图生视频/编辑/续拍）、真实额度读取、One-Tap 续签、代理出口、扩展导入必须真机+真实账号验收，离线测试不得冒充 |

## 回归护栏（后续阶段）

1. 每次改动前先跑离线基线并记录实际通过/失败数；失败先区分原有失败与新引入。
2. 改 web/ 后重建 admin.html 并校验同步（build_admin --check 思路），布局测试测的是 admin.html。
3. engine 选择器/文案正则改动须配 fixture 测试；上游改版时先跑 verify 类诊断（开发工具，不进正式包）。
4. 账号/任务数据迁移先备份、失败回滚；不静默丢账号。
5. 打包后验成品本身：干净解压/安装、启动、打开主界面、健康检查、关闭无残留进程；源码测试通过不等于安装包能打开。
6. 真机验收清单分开列：离线已验 vs 等真机验，每步可截图反馈。
