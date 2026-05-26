# Design Document: UX Enhancement and Documentation

## Overview

本设计文档描述百度网盘自动下载 Bot 项目的用户体验增强与文档补充功能的技术实现方案。

功能分为三大类：
1. **二维码重新生成** — Web 控制台新增"重新生成二维码"按钮，TG Bot 菜单新增"🔄 重新生成二维码"命令
2. **UX 改进** — 二维码过期自动检测与遮罩提示、登录成功自动刷新、操作反馈优化（loading 状态、toast 消息）
3. **项目文档** — 创建 PROJECT_STATUS.md 和 USER_GUIDE.md

### 设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 前端框架 | 保持 Vanilla JS | 项目已有模式，无需引入构建工具 |
| Toast 实现 | 纯 CSS + JS 自定义 | 避免引入第三方 UI 库 |
| 轮询机制 | setInterval + 状态标志 | 简单可靠，与现有 4 秒轮询一致 |
| 过期检测 | 前端计时器 (180s) | 后端已返回 created_at，前端可自行计算 |
| 文档格式 | Markdown | 项目标准，GitHub 原生渲染 |

## Architecture

### 系统架构（现有 + 新增）

```mermaid
graph TB
    subgraph "用户交互层"
        TG[Telegram App]
        Browser[Web Browser]
    end

    subgraph "Bot 服务 (Python)"
        TGBot[tg_bot.py / bot.py]
        Dashboard[dashboard.py]
        BackendCtrl[backend_control.py]
    end

    subgraph "后端服务"
        BaiduPCS[BaiduPCS-Rust :18888]
    end

    TG -->|Long Polling| TGBot
    Browser -->|HTTP :5000| Dashboard
    TGBot --> BackendCtrl
    Dashboard --> BackendCtrl
    BackendCtrl -->|REST API| BaiduPCS

    style TG fill:#2563eb,color:#fff
    style Browser fill:#2563eb,color:#fff
    style BaiduPCS fill:#7c3aed,color:#fff
```

### 变更范围

| 文件 | 变更类型 | 说明 |
|------|----------|------|
| `dashboard.py` | 修改 | DASHBOARD_HTML 中新增重新生成按钮、过期遮罩、toast 系统、轮询状态机 |
| `bot.py` | 修改 | `handle_menu_command` 新增"🔄 重新生成二维码"分支 |
| `backend_control.py` | 修改 | `main_menu_markup` 键盘布局调整 |
| `PROJECT_STATUS.md` | 新增 | 项目现状文档 |
| `USER_GUIDE.md` | 新增 | 用户使用文档 |

## Components and Interfaces

### 1. Web Console 前端组件

#### 1.1 重新生成二维码按钮

位置：登录与控制面板的 toolbar 区域，紧跟"生成登录二维码"按钮之后。

```javascript
// 新增函数
async function regenerateQr() {
  // 1. 禁用按钮，显示 loading
  // 2. POST /api/auth/qrcode/generate (timeout: 20s)
  // 3. 成功：更新二维码图片、sign、时间、状态；显示成功 toast
  // 4. 失败：显示错误 toast；恢复按钮
  // 5. 超时：AbortController 取消请求；显示超时 toast；恢复按钮
}
```

#### 1.2 二维码过期检测与遮罩

```javascript
// 过期检测逻辑
let qrExpiryTimer = null;

function startQrExpiryWatch(createdAt) {
  clearTimeout(qrExpiryTimer);
  const elapsed = Date.now() / 1000 - createdAt;
  const remaining = Math.max(0, 180 - elapsed);
  qrExpiryTimer = setTimeout(() => {
    showQrExpiredOverlay();
    stopQrPolling();
  }, remaining * 1000);
}

function showQrExpiredOverlay() {
  // 在 .qr-box 上叠加 50% 透明遮罩
  // 遮罩中央放置"重新生成"按钮
  // 点击按钮触发 regenerateQr()
}
```

#### 1.3 登录状态自动轮询

```javascript
let qrPollInterval = null;
let qrPollFailCount = 0;
const QR_POLL_INTERVAL = 4000;
const QR_POLL_MAX_FAILS = 3;

function startQrPolling(sign) {
  stopQrPolling();
  qrPollFailCount = 0;
  qrPollInterval = setInterval(async () => {
    try {
      const resp = await fetch(`/api/auth/qrcode/status?sign=${sign}`);
      const data = await resp.json();
      qrPollFailCount = 0;
      
      if (data.payload?.code === 0) {
        // 登录成功
        stopQrPolling();
        showLoginSuccess(data);
      }
    } catch (e) {
      qrPollFailCount++;
      if (qrPollFailCount >= QR_POLL_MAX_FAILS) {
        stopQrPolling();
        showToast('网络错误，轮询已停止', 'error');
      }
    }
  }, QR_POLL_INTERVAL);
}

function stopQrPolling() {
  if (qrPollInterval) {
    clearInterval(qrPollInterval);
    qrPollInterval = null;
  }
}
```

#### 1.4 Toast 通知系统

```javascript
function showToast(message, type = 'success', duration = null) {
  // type: 'success' | 'error' | 'info'
  // duration: success=3000, error=10000 (可手动关闭)
  // 创建 DOM 元素，添加到 toast 容器
  // 自动消失或手动关闭
}
```

#### 1.5 按钮 Loading 状态

```javascript
function setButtonLoading(btn, loading) {
  btn.disabled = loading;
  if (loading) {
    btn.dataset.originalText = btn.textContent;
    btn.innerHTML = '<span class="spinner"></span> 处理中...';
  } else {
    btn.textContent = btn.dataset.originalText || btn.textContent;
  }
}
```

### 2. TG Bot 菜单扩展

#### 2.1 键盘布局变更 (backend_control.py)

```python
def main_menu_markup() -> dict[str, Any]:
    return {
        "keyboard": [
            [
                {"text": "🖼 获取登录二维码"},
                {"text": "🔄 重新生成二维码"},
                {"text": "🔐 登录状态"},
            ],
            [
                {"text": "🚪 退出登录"},
                {"text": "⏸ 暂停全部任务"},
                {"text": "▶️ 恢复全部任务"},
            ],
            [
                {"text": "📊 系统状态"},
                {"text": "⚙️ 下载设置"},
                {"text": "🌐 打开控制台"},
            ],
            [{"text": "❓ 帮助"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }
```

#### 2.2 命令处理 (bot.py)

在 `handle_menu_command` 中新增分支：

```python
if text == "🔄 重新生成二维码":
    if not check_backend():
        send_tg_safe(chat_id, "❌ 后端服务不可用，无法生成二维码", markdown=False, reply_markup=main_menu_markup())
        return True
    try:
        ok, message, _ = send_login_qrcode_to_tg(chat_id)
        if ok:
            send_tg_safe(chat_id, "✅ 已重新生成二维码，请使用百度网盘 APP 扫码登录", markdown=False, reply_markup=main_menu_markup())
        else:
            send_tg_safe(chat_id, f"❌ 重新生成失败: {message}", markdown=False, reply_markup=main_menu_markup())
    except Exception as exc:
        send_tg_safe(chat_id, f"❌ 重新生成失败: {exc}", markdown=False, reply_markup=main_menu_markup())
    return True
```

### 3. Flask API（无新增端点）

现有 `/api/auth/qrcode/generate` 端点已满足重新生成需求。前端调用同一端点即可获取新二维码（后端每次调用都会生成全新二维码，使旧二维码失效）。

### 4. 文档组件

#### 4.1 PROJECT_STATUS.md 结构

```
# 项目现状文档
## 文档版本
## 项目概述
## 架构图
## 模块说明
  - tg_bot.py
  - bot.py
  - backend_control.py
  - dashboard.py
  - extractor.py
## 部署方式
  - Windows 原生部署
  - Docker Compose 部署
## 已知问题与限制
## 后续开发建议
```

#### 4.2 USER_GUIDE.md 结构

```
# 用户使用文档
## 快速开始（≤10 步）
## 环境要求
## 配置说明（.env 表格）
## Telegram Bot 使用
## Web 控制台使用
## Docker 部署
## Windows 原生部署
## 常见问题（≥5 条）
```

## Data Models

### QR 状态模型（前端）

```typescript
interface QrState {
  sign: string;           // 二维码签名标识
  image_base64: string;   // data URL 格式的二维码图片
  qrcode_url: string;     // 二维码对应的 URL
  created_at: number;     // Unix 时间戳（秒）
  last_status: string;    // "等待扫码" | "已扫码" | "已确认" | "已过期"
  last_payload: object | null;
}
```

### Toast 消息模型（前端）

```typescript
interface ToastMessage {
  id: string;             // 唯一标识（用于手动关闭）
  message: string;        // 显示文本
  type: 'success' | 'error' | 'info';
  duration: number;       // 自动消失时间（ms），0 表示不自动消失
  closable: boolean;      // 是否可手动关闭
}
```

### 轮询状态模型（前端）

```typescript
interface PollState {
  active: boolean;        // 是否正在轮询
  sign: string;           // 当前轮询的二维码 sign
  failCount: number;      // 连续失败次数
  startedAt: number;      // 轮询开始时间
}
```

### 文档无数据模型

Requirements 6 和 7 为纯文档输出，不涉及运行时数据模型。

## Error Handling

### Web Console 错误处理策略

| 场景 | 处理方式 |
|------|----------|
| 后端不可达 | 红色 toast "后端服务不可达，请检查 BaiduPCS-Rust 是否运行" |
| API 返回错误 | 红色 toast 显示后端返回的 message 字段 |
| 请求超时 (20s/30s) | AbortController 取消请求，红色 toast "请求超时" |
| 网络错误 | 轮询场景：计数器累加，3 次后停止并提示；按钮场景：红色 toast |
| 二维码过期 | 遮罩覆盖 + "重新生成"按钮，停止轮询 |

### TG Bot 错误处理策略

| 场景 | 处理方式 |
|------|----------|
| 后端不可达 | 回复 "❌ 后端服务不可用，无法生成二维码" |
| 二维码生成失败 | 回复 "❌ 重新生成失败: {具体原因}" |
| 图片数据解析失败 | 回复 "❌ 重新生成失败: 图片数据无法解析" |
| TG API 发送失败 | 打印日志，静默失败（已有 send_tg_safe 机制） |

### 超时配置

| 操作 | 超时时间 | 说明 |
|------|----------|------|
| 生成二维码 | 20 秒 | 前端 AbortController |
| 通用操作按钮 | 30 秒 | 按钮恢复 + 错误提示 |
| 二维码有效期 | 180 秒 | 前端计时器触发过期 |
| 轮询间隔 | 4 秒 | 与现有 fetchState 一致 |
| 连续失败阈值 | 3 次 | 停止轮询并提示 |

## Testing Strategy

### 为什么不使用 Property-Based Testing

本功能不适合 PBT，原因如下：

1. **UI 渲染为主** — Requirements 1-5 主要涉及前端 DOM 操作、CSS 动画、按钮状态切换，属于 UI rendering 范畴
2. **简单命令分发** — TG Bot 的菜单命令处理是简单的 if/elif 分支，输入空间有限且确定
3. **纯文档输出** — Requirements 6-7 是 Markdown 文件创建，无运行时逻辑
4. **外部服务依赖** — 二维码生成/轮询依赖 BaiduPCS-Rust 后端 API，属于集成测试范畴

### 测试策略

#### 单元测试（Example-Based）

| 测试目标 | 测试内容 |
|----------|----------|
| `main_menu_markup()` | 验证键盘布局包含"🔄 重新生成二维码"按钮 |
| `handle_menu_command` | 验证"🔄 重新生成二维码"命令正确调用 `send_login_qrcode_to_tg` |
| `handle_menu_command` | 验证后端不可达时返回错误消息 |
| Toast 显示逻辑 | 验证 success/error 类型的持续时间和样式 |
| 过期检测逻辑 | 验证 180 秒后触发过期回调 |

#### 集成测试

| 测试目标 | 测试内容 |
|----------|----------|
| `/api/auth/qrcode/generate` | Mock 后端，验证成功/失败响应格式 |
| 轮询状态机 | Mock 后端返回不同状态，验证前端状态转换 |
| 完整登录流程 | 生成 → 轮询 → 成功/过期 的端到端流程 |

#### 文档验证

| 验证项 | 方法 |
|--------|------|
| PROJECT_STATUS.md 结构 | 检查必需章节标题存在 |
| USER_GUIDE.md 结构 | 检查必需章节标题存在 |
| .env 配置表格完整性 | 检查所有配置项均有说明 |
| 常见问题数量 | 检查 ≥ 5 条 FAQ |

### 测试工具

- **Python 单元测试**: pytest + pytest-mock
- **前端逻辑测试**: 手动测试（项目无前端测试框架，Vanilla JS 内嵌模板）
- **集成测试**: pytest + Flask test client
- **文档验证**: 简单脚本检查 Markdown 结构
