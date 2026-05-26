# Requirements Document

## Introduction

本需求文档描述百度网盘自动下载 Bot 项目的用户体验增强与文档补充功能。主要包含三个方面：

1. **重新生成登录二维码** — 在 Web 控制台和 Telegram Bot 菜单中增加显式的"重新生成二维码"操作，使用户在二维码过期或扫码失败时无需刷新页面即可快速获取新二维码。
2. **用户体验改进** — 包括二维码过期自动提示、登录成功自动刷新状态、操作反馈优化等。
3. **项目文档** — 创建项目现状文档（面向开发者/维护者）和用户使用文档（面向最终用户）。

## Glossary

- **Web_Console**: 运行在端口 5000 的 Flask Web 控制台（标题为 "Baidu Bot Console"），提供任务管理、登录控制等功能
- **TG_Bot**: 通过 Telegram Bot API 与用户交互的 Python 服务，支持 Long Polling 消息处理
- **Backend**: BaiduPCS-Rust 后端服务，运行在端口 18888，提供百度网盘 API 代理
- **QR_Code**: 百度网盘登录二维码，由 Backend 生成，有效期约 180 秒
- **Login_Session**: 百度网盘的登录会话状态，通过扫码登录获取
- **Project_Status_Doc**: 项目现状文档，描述项目架构、模块职责、当前状态和已知问题
- **User_Guide_Doc**: 用户使用文档，面向最终用户，描述安装、配置和日常使用方法

## Requirements

### Requirement 1: 重新生成登录二维码（Web 控制台）

**User Story:** 作为用户，我希望在 Web 控制台中能够一键重新生成登录二维码，以便在二维码过期或扫码失败时快速获取新的二维码而无需刷新整个页面。

#### Acceptance Criteria

1. WHEN 用户点击 Web_Console 中的"重新生成二维码"按钮, THE Web_Console SHALL 向 Backend 发送 POST 请求生成新的 QR_Code，并在二维码显示区域替换当前二维码图片为新生成的二维码图片
2. WHILE QR_Code 正在生成中, THE Web_Console SHALL 在二维码显示区域显示加载状态指示器（替换旧二维码图片）并禁用"重新生成二维码"按钮，直到生成请求返回成功或失败响应
3. IF Backend 未启动（健康检查失败）, THEN THE Web_Console SHALL 在状态区域显示错误信息指明后端服务不可达
4. IF Backend 已启动但生成 QR_Code 的 API 调用返回失败, THEN THE Web_Console SHALL 在状态区域显示错误信息包含 Backend 返回的失败原因
5. WHEN 新的 QR_Code 生成成功, THE Web_Console SHALL 更新二维码 sign 值、生成时间（格式化为本地时间）和二维码状态字段为当前最新值
6. IF QR_Code 生成请求在 20 秒内未返回响应, THEN THE Web_Console SHALL 取消该请求、重新启用"重新生成二维码"按钮并在状态区域显示超时错误信息

### Requirement 2: 重新生成登录二维码（Telegram Bot）

**User Story:** 作为用户，我希望在 Telegram Bot 中能够通过菜单命令重新生成登录二维码，以便在移动端快速完成重新登录操作。

#### Acceptance Criteria

1. THE TG_Bot SHALL 在主菜单键盘的第一行中提供"🔄 重新生成二维码"按钮，紧跟在"🖼 获取登录二维码"按钮之后显示
2. WHEN 用户点击"🔄 重新生成二维码", THE TG_Bot SHALL 调用 Backend 生成一个全新的登录二维码（使先前生成的二维码失效），并在 30 秒内将二维码以 PNG 图片形式发送到当前对话
3. WHEN 重新生成成功, THE TG_Bot SHALL 在图片 caption 中显示"已重新生成二维码，请使用百度网盘 APP 扫码登录"，并在图片下方发送一条带有 ✅ 前缀的文本确认消息
4. IF Backend 未启动, THEN THE TG_Bot SHALL 回复一条带有 ❌ 前缀的文本消息，内容指明后端服务不可用
5. IF Backend 已启动但二维码生成请求失败或图片数据无法解析, THEN THE TG_Bot SHALL 回复一条带有 ❌ 前缀的文本消息，内容指明生成失败的具体原因

### Requirement 3: 二维码过期自动提示

**User Story:** 作为用户，我希望系统能在二维码过期时自动提示我，以便我知道需要重新生成二维码而不是继续等待。

#### Acceptance Criteria

1. WHILE Web_Console 正在显示 QR_Code, THE Web_Console SHALL 每 4 秒轮询一次二维码状态
2. WHEN QR_Code 已超过 180 秒未被扫描, THE Web_Console SHALL 停止轮询并在二维码区域显示"二维码已过期，请重新生成"的提示文字
3. WHEN QR_Code 过期, THE Web_Console SHALL 在二维码图片上叠加 50% 透明度的遮罩层并在遮罩层中央显示"重新生成"按钮
4. WHEN 用户点击遮罩层上的"重新生成"按钮, THE Web_Console SHALL 触发与 Requirement 1 相同的重新生成流程
5. IF 轮询请求因网络错误失败, THEN THE Web_Console SHALL 继续按原间隔重试，连续失败 3 次后在状态区域显示网络错误提示

### Requirement 4: 登录成功自动状态刷新

**User Story:** 作为用户，我希望扫码登录成功后系统能自动更新界面状态，以便我无需手动点击"检查扫码状态"即可确认登录结果。

#### Acceptance Criteria

1. WHILE QR_Code 处于等待扫码状态, THE Web_Console SHALL 每 4 秒轮询一次 Backend 登录状态，直到登录成功或二维码过期（180 秒）后停止轮询
2. WHEN 轮询检测到登录成功, THE Web_Console SHALL 停止轮询、隐藏二维码区域，并显示用户昵称；若昵称不可用则显示用户名，若均不可用则显示"未知用户"
3. WHEN 登录成功, THE Web_Console SHALL 在状态区域显示"✅ 登录成功：{用户昵称}"的提示信息
4. IF 轮询请求因网络错误或 Backend 无响应而失败, THEN THE Web_Console SHALL 继续按原间隔重试轮询，连续失败 3 次后在状态区域显示错误提示信息并停止轮询
5. IF 轮询检测到登录失败（非过期、非等待中的错误状态）, THEN THE Web_Console SHALL 停止轮询并在状态区域显示包含错误原因的提示信息

### Requirement 5: 操作反馈优化

**User Story:** 作为用户，我希望所有控制台操作都有清晰的视觉反馈，以便我能确认操作是否成功执行。

#### Acceptance Criteria

1. WHEN 用户在 Web_Console 中点击任何操作按钮, THE Web_Console SHALL 将该按钮置为禁用状态并在按钮上显示旋转加载指示器，直到操作完成或超过 30 秒超时时间
2. WHEN 操作成功完成, THE Web_Console SHALL 显示绿色的成功提示消息，持续 3 秒后自动消失
3. IF 操作失败, THEN THE Web_Console SHALL 显示红色的错误提示消息，消息内容包含后端 API 返回的错误描述文本，该消息持续显示直到用户手动关闭或 10 秒后自动消失
4. THE TG_Bot SHALL 在每个用户触发的命令响应消息中使用统一的 emoji 前缀标识操作结果（✅ 成功、❌ 失败、⏳ 处理中）
5. IF Web_Console 的操作请求在 30 秒内未收到后端响应, THEN THE Web_Console SHALL 恢复按钮为可点击状态，并显示红色的超时错误提示消息指示网络请求超时

### Requirement 6: 项目现状文档

**User Story:** 作为开发者或维护者，我希望有一份完整的项目现状文档，以便我能快速了解项目架构、模块职责、部署方式和已知限制。

#### Acceptance Criteria

1. THE Project_Status_Doc SHALL 包含项目概述章节，描述项目的核心功能（百度网盘自动下载、Telegram Bot 交互、Web 管理控制台）和技术栈（BaiduPCS-Rust、Python、Flask）
2. THE Project_Status_Doc SHALL 包含架构图章节，以文本形式描述 BaiduPCS-Rust 后端服务、Telegram Bot 模块、Flask Web 控制台之间的调用关系和通信端口
3. THE Project_Status_Doc SHALL 包含模块说明章节，列出每个 Python 源文件（tg_bot.py、backend_control.py、bot.py、dashboard.py、extractor.py）的职责描述和所有公开函数的用途说明
4. THE Project_Status_Doc SHALL 包含部署方式章节，分别描述 Windows 原生部署和 Docker Compose 部署的完整步骤，每种方式包含前置条件、启动命令和验证方法
5. THE Project_Status_Doc SHALL 包含已知问题与限制章节，列出当前版本不少于 1 条的已知缺陷或功能限制，每条包含问题描述和影响范围
6. THE Project_Status_Doc SHALL 包含后续开发建议章节，列出不少于 1 条推荐的改进方向，每条包含建议内容和预期收益
7. THE Project_Status_Doc SHALL 以 Markdown 格式保存在项目根目录，文件名为 `PROJECT_STATUS.md`
8. THE Project_Status_Doc SHALL 在文档顶部包含文档版本标识，记录对应的 Git commit hash 或版本号和最后更新日期

### Requirement 7: 用户使用文档

**User Story:** 作为最终用户，我希望有一份清晰的使用文档，以便我能按照步骤完成安装、配置和日常使用。

#### Acceptance Criteria

1. THE User_Guide_Doc SHALL 包含快速开始章节，以不超过 10 个编号步骤描述从零开始运行项目的流程，涵盖环境准备、配置文件创建、服务启动和首次登录验证
2. THE User_Guide_Doc SHALL 包含环境要求章节，列出所需的操作系统（Windows 10+/Linux）、Python 版本、Docker 及 docker-compose 版本，并为每项注明最低版本号
3. THE User_Guide_Doc SHALL 包含配置说明章节，以表格形式逐项解释 `.env` 文件中每个配置项（BOT_TOKEN、MY_USER_ID、BACKEND_URL、PUSH_URL、DEFAULT_SAVE_PATH、DEFAULT_LOCAL_PATH、BACKEND_CONFIG_DIR、DASHBOARD_PORT、DASHBOARD_PUBLIC_URL、POLL_INTERVAL）的含义、数据类型、默认值和取值约束
4. THE User_Guide_Doc SHALL 包含 Telegram Bot 使用章节，描述所有菜单命令（获取登录二维码、登录状态、退出登录、暂停全部任务、恢复全部任务、系统状态、下载设置、打开控制台、帮助）的功能说明和预期响应
5. THE User_Guide_Doc SHALL 包含 Web 控制台使用章节，分别描述文件浏览、下载管理、登录控制和自动备份功能区域的操作方法
6. THE User_Guide_Doc SHALL 包含常见问题章节，列出至少 5 个常见问题及其解决方案
7. THE User_Guide_Doc SHALL 包含 Docker 部署章节，描述使用 docker-compose 部署的流程，包括目录结构创建、.env 文件配置、容器启动命令、服务状态验证和日志查看方法
8. THE User_Guide_Doc SHALL 包含 Windows 原生部署章节，描述在 Windows 环境下不使用 Docker 直接运行项目的流程，包括依赖安装、后端启动和 Bot 启动步骤
9. THE User_Guide_Doc SHALL 以 Markdown 格式保存在项目根目录，文件名为 `USER_GUIDE.md`
