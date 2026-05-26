# Implementation Plan: UX Enhancement and Documentation

## Overview

本实现计划将 UX 增强与文档功能拆分为可增量执行的编码任务。基础设施（Toast 系统、按钮 Loading 状态）优先实现，后续功能依赖这些基础组件。文档任务独立于代码变更，可并行执行。

## Tasks

- [ ] 1. 实现 Web Console 基础 UX 组件（Toast 系统 + 按钮 Loading）
  - [ ] 1.1 在 dashboard.py 的 DASHBOARD_HTML 中实现 Toast 通知系统
    - 在 `<style>` 中添加 toast 容器和消息的 CSS 样式（固定定位右上角，支持 success/error/info 三种类型配色）
    - 在 `<body>` 末尾添加 `<div id="toast-container">` 容器
    - 在 `<script>` 中实现 `showToast(message, type, duration)` 函数：success 类型默认 3 秒消失，error 类型默认 10 秒消失且可手动关闭
    - Toast 消息应有淡入/淡出动画效果
    - _Requirements: 5.2, 5.3_

  - [ ] 1.2 在 dashboard.py 的 DASHBOARD_HTML 中实现按钮 Loading 状态工具函数
    - 在 `<style>` 中添加 `.spinner` 旋转动画 CSS
    - 在 `<script>` 中实现 `setButtonLoading(btn, loading)` 函数：loading=true 时禁用按钮并显示旋转图标 + "处理中..."；loading=false 时恢复原始文本和可点击状态
    - 实现 `withLoading(btn, asyncFn)` 包装函数：自动管理 loading 状态，30 秒超时自动恢复按钮并显示超时 toast
    - _Requirements: 5.1, 5.5_

- [ ] 2. 实现 Web Console 重新生成二维码功能
  - [ ] 2.1 在 dashboard.py 的 DASHBOARD_HTML toolbar 区域添加"重新生成二维码"按钮
    - 在"生成登录二维码"按钮之后添加 `<button onclick="regenerateQr()">重新生成二维码</button>`
    - 实现 `regenerateQr()` 函数：使用 `withLoading` 包装，POST `/api/auth/qrcode/generate`，设置 20 秒 AbortController 超时
    - 成功时更新二维码图片、sign、生成时间、状态字段，并显示成功 toast
    - 失败时显示错误 toast（包含后端返回的错误信息）
    - 超时时取消请求、恢复按钮、显示超时 toast
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_

- [ ] 3. 实现二维码过期自动检测与遮罩
  - [ ] 3.1 在 dashboard.py 的 DASHBOARD_HTML 中实现二维码过期检测和遮罩 UI
    - 在 `<style>` 中添加 `.qr-overlay` 遮罩样式（50% 透明度背景，居中按钮）
    - 在 `<script>` 中实现 `startQrExpiryWatch(createdAt)` 函数：计算剩余有效时间（180 秒 - 已过时间），到期后调用 `showQrExpiredOverlay()`
    - 实现 `showQrExpiredOverlay()` 函数：在 `.qr-box` 上叠加遮罩层，显示"二维码已过期"文字和"重新生成"按钮
    - 遮罩上的"重新生成"按钮点击后触发 `regenerateQr()` 并移除遮罩
    - 在 `renderAuth()` 中当 `qr_state.created_at` 存在时调用 `startQrExpiryWatch()`
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

- [ ] 4. 实现登录状态自动轮询
  - [ ] 4.1 在 dashboard.py 的 DASHBOARD_HTML 中实现二维码扫码状态轮询状态机
    - 在 `<script>` 中实现 `startQrPolling(sign)` 函数：每 4 秒轮询 `/api/auth/qrcode/status`
    - 实现 `stopQrPolling()` 函数：清除 interval
    - 轮询检测到登录成功时：停止轮询、隐藏二维码区域、显示用户昵称、显示成功 toast "✅ 登录成功：{昵称}"
    - 轮询连续失败 3 次时：停止轮询、显示网络错误 toast
    - 轮询检测到非过期/非等待的错误状态时：停止轮询、显示错误 toast
    - 在 `generateQr()` 和 `regenerateQr()` 成功后启动轮询
    - 二维码过期时停止轮询
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 3.1, 3.5_

- [ ] 5. 为现有操作按钮集成 Loading 和 Toast 反馈
  - [ ] 5.1 改造 dashboard.py 中所有现有操作函数使用 withLoading 和 showToast
    - 改造 `generateQr()`、`checkQrStatus()`、`sendQrToTelegram()`、`logoutBackend()` 使用 `withLoading` 包装
    - 改造 `pauseAll()`、`resumeAll()`、`clearCompleted()`、`clearFailed()`、`saveSettings()` 使用 `withLoading` 包装
    - 每个操作成功后显示绿色 toast，失败后显示红色 toast（包含错误信息）
    - 为每个按钮添加唯一 id 属性以便 `withLoading` 引用
    - _Requirements: 5.1, 5.2, 5.3, 5.5_

- [ ] 6. Checkpoint - 确保 Web Console 功能完整
  - 确保所有 Web Console 变更在 dashboard.py 中正确集成，HTML/CSS/JS 无语法错误。
  - 确保所有测试通过，ask the user if questions arise.

- [ ] 7. 实现 TG Bot 重新生成二维码功能
  - [ ] 7.1 修改 backend_control.py 中的 main_menu_markup 键盘布局
    - 将第一行改为 `["🖼 获取登录二维码", "🔄 重新生成二维码", "🔐 登录状态"]`
    - 将第二行改为 `["🚪 退出登录", "⏸ 暂停全部任务", "▶️ 恢复全部任务"]`
    - 将第三行改为 `["📊 系统状态", "⚙️ 下载设置", "🌐 打开控制台"]`
    - 第四行保持 `["❓ 帮助"]`
    - _Requirements: 2.1_

  - [ ] 7.2 在 bot.py 的 handle_menu_command 中添加"🔄 重新生成二维码"命令处理
    - 在 `if text == "🖼 获取登录二维码"` 分支之后添加新分支
    - 先检查 `check_backend()`，不可达时回复 "❌ 后端服务不可用，无法生成二维码"
    - 调用 `send_login_qrcode_to_tg(chat_id)` 发送新二维码图片
    - 成功时额外发送 "✅ 已重新生成二维码，请使用百度网盘 APP 扫码登录"
    - 失败时回复 "❌ 重新生成失败: {具体原因}"
    - 异常时回复 "❌ 重新生成失败: {异常信息}"
    - _Requirements: 2.2, 2.3, 2.4, 2.5_

- [ ] 8. 确认 TG Bot emoji 前缀一致性
  - [ ] 8.1 审查并确保 bot.py 中所有命令响应使用统一 emoji 前缀
    - 检查所有 `send_tg_safe` 调用，确保成功消息使用 ✅ 前缀、失败消息使用 ❌ 前缀、处理中消息使用 ⏳ 前缀
    - 如有不一致的地方进行修正
    - _Requirements: 5.4_

- [ ] 9. Checkpoint - 确保 Bot 功能完整
  - 确保所有测试通过，ask the user if questions arise.

- [ ] 10. 创建 PROJECT_STATUS.md
  - [ ] 10.1 在项目根目录创建 PROJECT_STATUS.md 文件
    - 文档顶部包含版本标识（Git commit hash 占位符）和最后更新日期
    - 包含项目概述章节：描述核心功能（百度网盘自动下载、TG Bot 交互、Web 管理控制台）和技术栈（BaiduPCS-Rust、Python、Flask）
    - 包含架构图章节：以文本形式描述 BaiduPCS-Rust 后端、TG Bot 模块、Flask Web 控制台之间的调用关系和通信端口
    - 包含模块说明章节：列出 tg_bot.py、bot.py、backend_control.py、dashboard.py、extractor.py 的职责和公开函数用途
    - 包含部署方式章节：分别描述 Windows 原生部署和 Docker Compose 部署的完整步骤
    - 包含已知问题与限制章节：至少 1 条已知缺陷或限制
    - 包含后续开发建议章节：至少 1 条改进方向
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8_

- [ ] 11. 创建 USER_GUIDE.md
  - [ ] 11.1 在项目根目录创建 USER_GUIDE.md 文件
    - 包含快速开始章节：不超过 10 个编号步骤，涵盖环境准备、配置文件创建、服务启动和首次登录验证
    - 包含环境要求章节：列出 OS、Python 版本、Docker/docker-compose 版本及最低版本号
    - 包含配置说明章节：以表格形式解释 .env 中所有配置项（BOT_TOKEN、MY_USER_ID、BACKEND_URL、PUSH_URL、DEFAULT_SAVE_PATH、DEFAULT_LOCAL_PATH、BACKEND_CONFIG_DIR、DASHBOARD_PORT、DASHBOARD_PUBLIC_URL、POLL_INTERVAL）
    - 包含 Telegram Bot 使用章节：描述所有菜单命令的功能和预期响应
    - 包含 Web 控制台使用章节：描述各功能区域的操作方法
    - 包含 Docker 部署章节：docker-compose 部署流程
    - 包含 Windows 原生部署章节：不使用 Docker 直接运行的流程
    - 包含常见问题章节：至少 5 条 FAQ
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9_

- [ ] 12. Final checkpoint - 全部完成验证
  - 确保所有文件变更无语法错误，文档结构完整。
  - 确保所有测试通过，ask the user if questions arise.

## Notes

- 任务按依赖顺序排列：Toast 系统和按钮 Loading 是基础组件，后续所有操作反馈都依赖它们
- Web Console 的所有变更集中在 dashboard.py 的 DASHBOARD_HTML 字符串中（内嵌 HTML/CSS/JS）
- TG Bot 变更涉及 backend_control.py（键盘布局）和 bot.py（命令处理）
- 文档任务（10、11）独立于代码变更，可与代码任务并行执行
- 无 PBT 测试 — 本功能为 UI/UX 改进和文档创建，不涉及可用属性测试验证的算法逻辑

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "10.1", "11.1"] },
    { "id": 1, "tasks": ["2.1", "7.1"] },
    { "id": 2, "tasks": ["3.1", "7.2", "8.1"] },
    { "id": 3, "tasks": ["4.1"] },
    { "id": 4, "tasks": ["5.1"] }
  ]
}
```
