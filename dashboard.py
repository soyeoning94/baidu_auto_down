from __future__ import annotations

from typing import Any, Callable

try:
    from flask import Flask, jsonify, render_template_string, request

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    Flask = None  # type: ignore[assignment]
    jsonify = render_template_string = request = None  # type: ignore[assignment]
    FLASK_AVAILABLE = False


DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Baidu Bot Console</title>
  <style>
    :root {
      --bg: #09101b;
      --bg2: #0f172a;
      --panel: rgba(15, 23, 42, 0.58);
      --line: rgba(255, 255, 255, 0.1);
      --text: #e5eefb;
      --sub: #9fb2cf;
      --mint: #6ee7b7;
      --blue: #7dd3fc;
      --rose: #fda4af;
      --violet: #c4b5fd;
      --amber: #fcd34d;
      --shadow: 0 24px 80px rgba(0, 0, 0, 0.35);
      --radius: 24px;
    }
    * { box-sizing: border-box; }
    html, body { margin: 0; min-height: 100%; font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; color: var(--text); }
    body {
      background:
        radial-gradient(circle at top left, rgba(56, 189, 248, 0.18), transparent 30%),
        radial-gradient(circle at top right, rgba(196, 181, 253, 0.18), transparent 28%),
        radial-gradient(circle at bottom left, rgba(110, 231, 183, 0.12), transparent 30%),
        linear-gradient(145deg, var(--bg) 0%, #111827 48%, var(--bg2) 100%);
      padding: 28px;
    }
    .shell { max-width: 1500px; margin: 0 auto; display: grid; gap: 22px; }
    .glass {
      background: var(--panel);
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      box-shadow: var(--shadow);
    }
    .hero { padding: 28px; display: grid; grid-template-columns: 2.2fr 1fr; gap: 18px; }
    .title { font-size: 34px; font-weight: 700; letter-spacing: 0.3px; margin-bottom: 10px; }
    .subtitle { color: var(--sub); font-size: 15px; line-height: 1.7; max-width: 760px; }
    .chips { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 18px; }
    .chip { padding: 10px 14px; border-radius: 999px; font-size: 13px; color: #dbeafe; border: 1px solid rgba(255,255,255,.08); background: rgba(255,255,255,.04); }
    .hero-side { border-left: 1px solid rgba(255,255,255,.08); padding-left: 18px; display: flex; flex-direction: column; justify-content: center; gap: 14px; }
    .meta-label { color: var(--sub); font-size: 12px; text-transform: uppercase; letter-spacing: .12em; }
    .meta-value { font-size: 16px; font-weight: 600; }
    .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 18px; }
    .stat-card { padding: 22px; }
    .stat-label { color: var(--sub); font-size: 13px; margin-bottom: 12px; }
    .stat-value { font-size: 34px; font-weight: 700; }
    .mint { color: var(--mint); } .blue { color: var(--blue); } .rose { color: var(--rose); } .violet { color: var(--violet); }
    .grid { display: grid; grid-template-columns: 1.05fr 1.15fr; gap: 22px; align-items: start; }
    .panel { padding: 22px; }
    .panel h2 { margin: 0 0 16px; font-size: 18px; font-weight: 700; }
    .toolbar { display: flex; flex-wrap: wrap; gap: 10px; }
    button {
      border: 0; border-radius: 14px; padding: 11px 16px; font-size: 14px; font-weight: 600; color: #eff6ff; cursor: pointer;
      transition: transform .16s ease, opacity .16s ease, background .16s ease;
      background: linear-gradient(135deg, rgba(96,165,250,.55), rgba(76, 29, 149, .55));
      box-shadow: 0 14px 30px rgba(15, 23, 42, .25);
    }
    button.secondary { background: rgba(255,255,255,.08); }
    button.warn { background: linear-gradient(135deg, rgba(251,191,36,.65), rgba(234,88,12,.6)); }
    button.danger { background: linear-gradient(135deg, rgba(251,113,133,.65), rgba(190,24,93,.6)); }
    button:hover { transform: translateY(-1px); opacity: .96; }
    .status-box {
      margin-top: 14px; padding: 14px 16px; border-radius: 18px; border: 1px solid rgba(255,255,255,.06);
      background: rgba(255,255,255,.03); color: var(--sub); font-size: 14px; line-height: 1.65; min-height: 72px; white-space: pre-wrap;
    }
    .qr-wrap { display: grid; grid-template-columns: 190px 1fr; gap: 18px; align-items: center; }
    .qr-box {
      width: 190px; height: 190px; border-radius: 24px; background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.08);
      display: flex; align-items: center; justify-content: center; overflow: hidden;
    }
    .qr-box img { width: 100%; height: 100%; object-fit: contain; background: white; }
    .qr-empty { color: var(--sub); font-size: 13px; text-align: center; padding: 20px; }
    .kv { display: grid; gap: 10px; margin-top: 8px; }
    .kv-row { display: grid; grid-template-columns: 120px 1fr; gap: 10px; align-items: start; font-size: 14px; }
    .kv-row .k { color: var(--sub); }
    .settings-form { display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; margin-top: 16px; }
    .field { padding: 14px; border-radius: 18px; background: rgba(255,255,255,.04); border: 1px solid rgba(255,255,255,.06); }
    .field label { display: block; color: var(--sub); font-size: 13px; margin-bottom: 8px; }
    .field input { width: 100%; border: none; outline: none; padding: 11px 12px; border-radius: 12px; background: rgba(255,255,255,.06); color: var(--text); font-size: 16px; }
    .tasks { display: grid; gap: 16px; }
    .task { padding: 18px; border-radius: 22px; border: 1px solid rgba(255,255,255,.08); background: rgba(255,255,255,.035); }
    .task-top { display: flex; gap: 12px; justify-content: space-between; align-items: start; margin-bottom: 14px; }
    .task-title { font-size: 18px; font-weight: 700; }
    .task-sub { color: var(--sub); font-size: 12px; margin-top: 6px; }
    .pill { border-radius: 999px; padding: 8px 12px; font-size: 12px; font-weight: 700; color: #fff; background: rgba(148,163,184,.2); white-space: nowrap; }
    .pill.done { background: rgba(34,197,94,.22); color: #86efac; }
    .pill.run { background: rgba(59,130,246,.22); color: #93c5fd; }
    .pill.err { background: rgba(244,63,94,.22); color: #fecdd3; }
    .pill.wait { background: rgba(148,163,184,.18); color: #cbd5e1; }
    .task-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 14px; }
    .mini { padding: 12px 14px; border-radius: 16px; background: rgba(255,255,255,.04); border: 1px solid rgba(255,255,255,.05); }
    .mini .k { color: var(--sub); font-size: 11px; letter-spacing: .08em; text-transform: uppercase; margin-bottom: 6px; }
    .mini .v { font-size: 13px; word-break: break-all; line-height: 1.5; }
    .progress { margin-top: 4px; border-top: 1px solid rgba(255,255,255,.06); padding-top: 14px; }
    .bar { width: 100%; height: 10px; border-radius: 999px; overflow: hidden; background: rgba(255,255,255,.08); margin-bottom: 10px; }
    .fill { height: 100%; background: linear-gradient(90deg, #67e8f9, #818cf8, #a78bfa); border-radius: 999px; }
    .progress-meta { display: flex; flex-wrap: wrap; gap: 16px; font-size: 13px; color: var(--sub); }
    .checks { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 14px; }
    .check { border-radius: 999px; padding: 8px 12px; font-size: 12px; background: rgba(255,255,255,.05); color: #b7c8df; }
    .check.ok { color: var(--mint); }
    .warn-box { margin-top: 14px; padding: 12px 14px; border-radius: 16px; background: rgba(244,63,94,.12); color: #fecdd3; font-size: 13px; line-height: 1.55; white-space: pre-wrap; }
    .empty { color: var(--sub); text-align: center; padding: 40px 12px; font-size: 14px; }
    @media (max-width: 1180px) {
      .hero, .grid { grid-template-columns: 1fr; }
      .hero-side { border-left: 0; padding-left: 0; border-top: 1px solid rgba(255,255,255,.08); padding-top: 18px; }
      .task-grid { grid-template-columns: repeat(2, 1fr); }
    }
    @media (max-width: 760px) {
      body { padding: 16px; }
      .stats, .settings-form, .task-grid, .qr-wrap { grid-template-columns: 1fr; }
      .title { font-size: 28px; }
      .qr-box { width: 100%; max-width: 260px; margin: 0 auto; }
      .kv-row { grid-template-columns: 1fr; }
      .task-top { flex-direction: column; }
    }
  </style>
</head>
<body>
  <div class="shell">
    <section class="hero glass">
      <div>
        <div class="title">Baidu Auto Console</div>
        <div class="subtitle">
          这是你的 TG 下载机器人控制台。这里会同时展示后端登录状态、二维码登录、下载并发设置、任务队列、自动解压结果，以及网页侧的一键控制能力。
        </div>
        <div class="chips" id="hero-chips"></div>
      </div>
      <div class="hero-side">
        <div><div class="meta-label">控制台地址</div><div class="meta-value" id="meta-url">-</div></div>
        <div><div class="meta-label">最近刷新</div><div class="meta-value" id="meta-updated">-</div></div>
        <div><div class="meta-label">当前执行</div><div class="meta-value" id="meta-current">空闲</div></div>
      </div>
    </section>
    <section class="stats">
      <div class="stat-card glass"><div class="stat-label">总任务</div><div class="stat-value violet" id="stat-total">0</div></div>
      <div class="stat-card glass"><div class="stat-label">进行中 / 待下载</div><div class="stat-value blue" id="stat-running">0</div></div>
      <div class="stat-card glass"><div class="stat-label">已完成</div><div class="stat-value mint" id="stat-done">0</div></div>
      <div class="stat-card glass"><div class="stat-label">失败 / 超时</div><div class="stat-value rose" id="stat-error">0</div></div>
    </section>
    <section class="grid">
      <div class="panel glass">
        <h2>登录与控制</h2>
        <div class="toolbar">
          <button onclick="generateQr()">生成登录二维码</button>
          <button class="secondary" onclick="checkQrStatus()">检查扫码状态</button>
          <button class="secondary" onclick="sendQrToTelegram()">发到 Telegram</button>
          <button class="danger" onclick="logoutBackend()">退出登录</button>
        </div>
        <div class="status-box" id="auth-status">等待加载登录状态…</div>
        <div class="qr-wrap" style="margin-top:18px;">
          <div class="qr-box" id="qr-box"><div class="qr-empty">点击“生成登录二维码”</div></div>
          <div>
            <div class="kv">
              <div class="kv-row"><div class="k">当前登录状态</div><div id="user-text">-</div></div>
              <div class="kv-row"><div class="k">二维码 sign</div><div id="qr-sign">-</div></div>
              <div class="kv-row"><div class="k">二维码生成时间</div><div id="qr-time">-</div></div>
              <div class="kv-row"><div class="k">最近二维码状态</div><div id="qr-status">-</div></div>
            </div>
          </div>
        </div>
      </div>
      <div class="panel glass">
        <h2>任务队列与下载设置</h2>
        <div class="toolbar">
          <button class="warn" onclick="pauseAll()">暂停全部任务</button>
          <button onclick="resumeAll()">恢复全部任务</button>
          <button class="secondary" onclick="clearCompleted()">清理已完成</button>
          <button class="secondary" onclick="clearFailed()">清理失败</button>
        </div>
        <div class="status-box" id="queue-status">等待加载任务状态…</div>
        <div class="settings-form">
          <div class="field"><label>全局下载线程数</label><input id="threads-input" type="number" min="1" max="32" /></div>
          <div class="field"><label>同时下载文件数</label><input id="concurrent-input" type="number" min="1" max="16" /></div>
        </div>
        <div class="toolbar" style="margin-top:14px;"><button onclick="saveSettings()">保存下载设置</button></div>
        <div class="status-box" id="settings-status">修改后会写入后端 app.toml。为避免中断当前任务，这里默认不强制重启后端。</div>
      </div>
    </section>
    <section class="panel glass">
      <h2>任务明细</h2>
      <div class="tasks" id="task-list"><div class="empty">暂无任务，等待 TG 消息进入队列。</div></div>
    </section>
  </div>
  <script>
    let latestState = null;
    function esc(v) { return String(v ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;"); }
    function statusPill(status) {
      if (status === "已完成") return "pill done";
      if (["下载中", "转存中", "等待中", "待下载"].includes(status)) return "pill run";
      if (["错误", "转存失败", "下载失败", "超时"].includes(status)) return "pill err";
      return "pill wait";
    }
    function checkChip(ok, label) { return `<span class="check ${ok ? "ok" : ""}">${ok ? "✅" : "⬜"} ${esc(label)}</span>`; }
    function fmtSize(bytes) {
      const n = Number(bytes || 0); if (!n) return "0 B";
      const units = ["B", "KB", "MB", "GB", "TB"]; const idx = Math.floor(Math.log(n) / Math.log(1024));
      return (n / Math.pow(1024, idx)).toFixed(2) + " " + units[idx];
    }
    function fmtSpeed(v) { const n = Number(v || 0); return n > 0 ? fmtSize(n) + "/s" : "0 B/s"; }
    function fmtRemain(sec) {
      const s = Number(sec || 0); if (!s) return "-";
      if (s < 60) return `${s}秒`; if (s < 3600) return `${Math.floor(s / 60)}分${s % 60}秒`;
      return `${Math.floor(s / 3600)}时${Math.floor((s % 3600) / 60)}分`;
    }
    function renderHero(state) {
      const chips = [`后端：${state.backend_healthy ? "在线" : "离线"}`, `登录：${esc(state.backend_user_text)}`, `队列：${state.queue_paused ? "已暂停" : "运行中"}`, `待处理：${state.queue_size}`];
      document.getElementById("hero-chips").innerHTML = chips.map(v => `<span class="chip">${v}</span>`).join("");
      document.getElementById("meta-url").textContent = state.dashboard_url;
      document.getElementById("meta-updated").textContent = state.updated_at;
      document.getElementById("meta-current").textContent = state.current_task_id ? `${state.current_task_id} · ${state.current_action || "处理中"}` : "空闲";
    }
    function renderStats(tasks) {
      document.getElementById("stat-total").textContent = tasks.length;
      document.getElementById("stat-running").textContent = tasks.filter(t => ["下载中", "转存中", "等待中", "待下载"].includes(t.status)).length;
      document.getElementById("stat-done").textContent = tasks.filter(t => t.status === "已完成").length;
      document.getElementById("stat-error").textContent = tasks.filter(t => ["错误", "转存失败", "下载失败", "超时"].includes(t.status)).length;
    }
    function renderAuth(state) {
      document.getElementById("auth-status").textContent =
        `后端状态：${state.backend_healthy ? "在线" : "离线"}\n` +
        `百度登录：${state.backend_user_text}\n` +
        `提示：Docker 部署时可以直接打开 Web 页面扫码，也可以点“发到 Telegram”把二维码发到当前 Bot 对话。`;
      const qr = state.qr_state || {};
      document.getElementById("user-text").textContent = state.backend_user_text || "-";
      document.getElementById("qr-sign").textContent = qr.sign || "-";
      document.getElementById("qr-time").textContent = qr.created_at ? new Date(qr.created_at * 1000).toLocaleString("zh-CN") : "-";
      document.getElementById("qr-status").textContent = qr.last_status || "-";
      const qrBox = document.getElementById("qr-box");
      qrBox.innerHTML = qr.image_base64 ? `<img alt="qr" src="${qr.image_base64}" />` : `<div class="qr-empty">点击“生成登录二维码”</div>`;
    }
    function renderQueue(state) {
      const current = state.current_task_id ? `${state.current_task_id} · ${state.current_action || "处理中"}` : "空闲";
      document.getElementById("queue-status").textContent = `队列状态：${state.queue_paused ? "已暂停" : "运行中"}\n排队任务数：${state.queue_size}\n当前执行：${current}`;
      document.getElementById("threads-input").value = state.settings.max_global_threads ?? "";
      document.getElementById("concurrent-input").value = state.settings.max_concurrent_tasks ?? "";
    }
    function renderTasks(tasks) {
      const wrap = document.getElementById("task-list");
      if (!tasks.length) { wrap.innerHTML = `<div class="empty">暂无任务，等待 TG 消息进入队列。</div>`; return; }
      wrap.innerHTML = tasks.map(t => {
        const p = t.progress;
        return `
          <article class="task">
            <div class="task-top">
              <div>
                <div class="task-title">${esc(t.file_name || "（等待文件名）")}</div>
                <div class="task-sub">任务ID ${esc(t.id)} · 创建 ${esc(t.created_at)} · 更新 ${esc(t.updated_at)}${t.elapsed ? ` · 耗时 ${esc(t.elapsed)}` : ""}</div>
              </div>
              <div class="${statusPill(t.status)}">${esc(t.status)}</div>
            </div>
            <div class="task-grid">
              <div class="mini"><div class="k">分享链接</div><div class="v">${esc(t.url)}</div></div>
              <div class="mini"><div class="k">网盘保存目录</div><div class="v">${esc(t.save_path)}</div></div>
              <div class="mini"><div class="k">本地保存目录</div><div class="v">${esc(t.local_path)}</div></div>
              <div class="mini"><div class="k">提取码</div><div class="v">${esc(t.password || "-")}</div></div>
              <div class="mini"><div class="k">解压码</div><div class="v">${esc(t.extract_code || "-")}</div></div>
              <div class="mini"><div class="k">解压状态</div><div class="v">${esc(t.extract_status || "未处理")}${t.extract_target ? `<br><span style="color:#9fb2cf">${esc(t.extract_target)}</span>` : ""}</div></div>
            </div>
            ${p ? `<div class="progress"><div class="bar"><div class="fill" style="width:${Math.min(Number(p.percent || 0), 100)}%"></div></div><div class="progress-meta"><span>进度 ${Number(p.percent || 0).toFixed(1)}%</span><span>已下载 ${fmtSize(p.downloaded)}</span><span>总大小 ${fmtSize(p.total)}</span><span>速度 ${fmtSpeed(p.speed)}</span><span>剩余 ${fmtRemain(p.remaining_sec)}</span><span>文件数 ${p.file_count}</span></div></div>` : ""}
            <div class="checks">
              ${checkChip(t.bot_received, "Bot 已收到")}
              ${checkChip(t.downloading, "正在下载")}
              ${checkChip(t.notify_downloading, "已推送下载中")}
              ${checkChip(t.download_done, "下载完成")}
              ${checkChip(t.notify_done, "已推送完成")}
            </div>
            ${(t.error || t.extract_error) ? `<div class="warn-box">${esc(t.error || t.extract_error)}</div>` : ""}
          </article>
        `;
      }).join("");
    }
    async function fetchState() {
      const resp = await fetch("/api/state"); latestState = await resp.json();
      renderHero(latestState); renderStats(latestState.tasks || []); renderAuth(latestState); renderQueue(latestState); renderTasks(latestState.tasks || []);
    }
    async function postJson(url, body) {
      const resp = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : "{}" });
      return await resp.json();
    }
    async function generateQr() { const data = await postJson("/api/auth/qrcode/generate"); document.getElementById("auth-status").textContent = data.message || "二维码已生成"; await fetchState(); }
    async function checkQrStatus() {
      const sign = latestState?.qr_state?.sign; const resp = await fetch("/api/auth/qrcode/status" + (sign ? `?sign=${encodeURIComponent(sign)}` : ""));
      const data = await resp.json(); document.getElementById("auth-status").textContent = data.message || JSON.stringify(data.payload || {}, null, 2); await fetchState();
    }
    async function sendQrToTelegram() { const data = await postJson("/api/actions/send-qrcode-to-tg"); document.getElementById("auth-status").textContent = data.message || "已发送"; await fetchState(); }
    async function logoutBackend() { const data = await postJson("/api/auth/logout"); document.getElementById("auth-status").textContent = data.message || "已退出登录"; await fetchState(); }
    async function pauseAll() { const data = await postJson("/api/actions/pause-all"); document.getElementById("queue-status").textContent = data.message || "已暂停"; await fetchState(); }
    async function resumeAll() { const data = await postJson("/api/actions/resume-all"); document.getElementById("queue-status").textContent = data.message || "已恢复"; await fetchState(); }
    async function clearCompleted() { const data = await postJson("/api/actions/clear-completed"); document.getElementById("queue-status").textContent = data.message || "已清理"; await fetchState(); }
    async function clearFailed() { const data = await postJson("/api/actions/clear-failed"); document.getElementById("queue-status").textContent = data.message || "已清理"; await fetchState(); }
    async function saveSettings() {
      const threads = Number(document.getElementById("threads-input").value || 0);
      const concurrent = Number(document.getElementById("concurrent-input").value || 0);
      const data = await postJson("/api/actions/settings", { max_global_threads: threads, max_concurrent_tasks: concurrent });
      document.getElementById("settings-status").textContent = data.message || "设置已保存"; await fetchState();
    }
    fetchState(); setInterval(fetchState, 4000);
  </script>
</body>
</html>
"""


def create_dashboard_app(
    *,
    build_state_payload: Callable[[], dict[str, Any]],
    generate_login_qrcode: Callable[[], dict[str, Any]],
    poll_login_qrcode_status: Callable[[str | None, int], dict[str, Any]],
    get_backend_user: Callable[[], dict[str, Any] | None],
    logout_backend: Callable[[], tuple[bool, str]],
    send_login_qrcode_to_tg: Callable[[int], tuple[bool, str, dict[str, Any] | None]],
    pause_all: Callable[[], tuple[bool, str]],
    resume_all: Callable[[], tuple[bool, str]],
    clear_completed: Callable[[], tuple[bool, str]],
    clear_failed: Callable[[], tuple[bool, str]],
    save_settings: Callable[[int | None, int | None], tuple[bool, str]],
    queue_pause: Callable[[], None],
    queue_resume: Callable[[], None],
    tg_user_id: int,
):
    if not FLASK_AVAILABLE:
        return None

    app = Flask(__name__)

    @app.route("/")
    def dashboard() -> str:
        return render_template_string(DASHBOARD_HTML)

    @app.route("/api/state")
    def api_state():
        return jsonify(build_state_payload())

    @app.route("/api/auth/qrcode/generate", methods=["POST"])
    def api_auth_qrcode_generate():
        try:
            data = generate_login_qrcode()
            return jsonify({"ok": True, "message": "二维码已生成", "data": data})
        except Exception as exc:
            return jsonify({"ok": False, "message": f"生成二维码失败: {exc}"}), 500

    @app.route("/api/auth/qrcode/status")
    def api_auth_qrcode_status():
        sign = request.args.get("sign") or None
        result = poll_login_qrcode_status(sign, 6)
        user = get_backend_user()
        if user:
            result["message"] = f"当前已登录: {user.get('nickname') or user.get('username') or '未知用户'}"
        return jsonify(result)

    @app.route("/api/auth/logout", methods=["POST"])
    def api_auth_logout():
        ok, message = logout_backend()
        return jsonify({"ok": ok, "message": message})

    @app.route("/api/actions/send-qrcode-to-tg", methods=["POST"])
    def api_send_qrcode_to_tg():
        ok, message, _ = send_login_qrcode_to_tg(tg_user_id)
        return jsonify({"ok": ok, "message": message})

    @app.route("/api/actions/pause-all", methods=["POST"])
    def api_pause_all():
        queue_pause()
        ok, message = pause_all()
        return jsonify({"ok": ok, "message": f"任务队列已暂停。{message}"})

    @app.route("/api/actions/resume-all", methods=["POST"])
    def api_resume_all():
        queue_resume()
        ok, message = resume_all()
        return jsonify({"ok": ok, "message": f"任务队列已恢复。{message}"})

    @app.route("/api/actions/clear-completed", methods=["POST"])
    def api_clear_completed():
        ok, message = clear_completed()
        return jsonify({"ok": ok, "message": message})

    @app.route("/api/actions/clear-failed", methods=["POST"])
    def api_clear_failed():
        ok, message = clear_failed()
        return jsonify({"ok": ok, "message": message})

    @app.route("/api/actions/settings", methods=["POST"])
    def api_save_settings():
        payload = request.get_json(silent=True) or {}
        threads = payload.get("max_global_threads")
        concurrent = payload.get("max_concurrent_tasks")
        ok, message = save_settings(
            int(threads) if threads is not None else None,
            int(concurrent) if concurrent is not None else None,
        )
        return jsonify({"ok": ok, "message": message})

    return app
