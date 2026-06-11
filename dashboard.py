from __future__ import annotations

from functools import wraps
from typing import Any, Callable

try:
    from flask import Flask, jsonify, redirect, render_template_string, request, session

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    Flask = None  # type: ignore[assignment]
    jsonify = redirect = render_template_string = request = session = None  # type: ignore[assignment]
    FLASK_AVAILABLE = False


APP_HTML = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>百度网盘任务中心</title>
  <style>
    :root {
      --bg: #f6f8fb;
      --side: #101828;
      --surface: #ffffff;
      --surface-2: #eef3f8;
      --line: #d9e1ea;
      --text: #172033;
      --muted: #637083;
      --accent: #2563eb;
      --accent-2: #059669;
      --danger: #dc2626;
      --warn: #b45309;
      --radius: 8px;
    }
    * { box-sizing: border-box; }
    html, body { margin: 0; min-height: 100%; font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; color: var(--text); background: var(--bg); }
    button, input, textarea { font: inherit; }
    .app { min-height: 100vh; display: grid; grid-template-columns: 232px 1fr; }
    .sidebar { background: var(--side); color: #fff; padding: 22px 16px; display: flex; flex-direction: column; gap: 18px; }
    .brand { font-size: 18px; font-weight: 700; padding: 0 8px 10px; }
    .nav { display: grid; gap: 8px; }
    .nav button { border: 0; border-radius: var(--radius); padding: 12px 14px; text-align: left; color: #cbd5e1; background: transparent; cursor: pointer; }
    .nav button.active { background: #24324a; color: #fff; }
    .main { padding: 24px; max-width: 1240px; width: 100%; }
    .topbar { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-bottom: 20px; }
    h1 { font-size: 24px; margin: 0; }
    .muted { color: var(--muted); font-size: 13px; }
    .grid { display: grid; gap: 16px; }
    .two { grid-template-columns: 1fr 1fr; }
    .panel { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); padding: 18px; }
    .panel h2 { margin: 0 0 14px; font-size: 17px; }
    .form { display: grid; gap: 13px; }
    label { display: grid; gap: 7px; font-size: 13px; font-weight: 600; }
    input, textarea { width: 100%; border: 1px solid var(--line); border-radius: var(--radius); padding: 11px 12px; background: #fff; color: var(--text); outline: none; }
    textarea { min-height: 150px; resize: vertical; line-height: 1.55; }
    input:focus, textarea:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(37, 99, 235, .12); }
    .actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    button.primary, button.secondary, button.danger, button.warn { border: 0; border-radius: var(--radius); padding: 11px 15px; font-weight: 700; cursor: pointer; }
    button.primary { background: var(--accent); color: #fff; }
    button.secondary { background: var(--surface-2); color: var(--text); }
    button.danger { background: var(--danger); color: #fff; }
    button.warn { background: #f59e0b; color: #111827; }
    .advanced summary { cursor: pointer; color: var(--accent); font-weight: 700; margin: 4px 0 10px; }
    .notice { border-radius: var(--radius); padding: 12px 14px; font-size: 14px; line-height: 1.6; background: var(--surface-2); color: var(--text); white-space: pre-wrap; }
    .notice.ok { background: #dcfce7; color: #14532d; }
    .notice.err { background: #fee2e2; color: #7f1d1d; }
    .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
    .stat { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); padding: 14px; }
    .stat .value { font-size: 26px; font-weight: 800; margin-top: 6px; }
    .tasks { display: grid; gap: 12px; }
    .task { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); padding: 15px; }
    .task-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
    .task-title { font-weight: 800; word-break: break-word; }
    .pill { white-space: nowrap; border-radius: 999px; padding: 6px 10px; font-size: 12px; font-weight: 800; background: #e2e8f0; color: #334155; }
    .pill.running, .pill.claimed, .pill.queued, .pill.stale { background: #dbeafe; color: #1d4ed8; }
    .pill.completed { background: #dcfce7; color: #166534; }
    .pill.failed, .pill.cancelled { background: #fee2e2; color: #991b1b; }
    .details { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-top: 12px; }
    .mini { background: #f8fafc; border: 1px solid #e5edf5; border-radius: var(--radius); padding: 10px; min-width: 0; }
    .mini .k { color: var(--muted); font-size: 12px; margin-bottom: 4px; }
    .mini .v { font-size: 13px; line-height: 1.45; word-break: break-all; }
    .bar { height: 9px; border-radius: 999px; background: #e2e8f0; overflow: hidden; margin-top: 12px; }
    .fill { height: 100%; background: var(--accent); }
    .progress-detail { color: var(--muted); font-size: 13px; margin-top: 7px; display: flex; flex-wrap: wrap; gap: 4px 16px; }
    .error { margin-top: 10px; color: #991b1b; background: #fee2e2; border-radius: var(--radius); padding: 10px; font-size: 13px; white-space: pre-wrap; }
    .auth-card { display: grid; grid-template-columns: 240px 1fr; gap: 18px; align-items: start; }
    .qr { width: 240px; height: 240px; border: 1px solid var(--line); border-radius: var(--radius); display: grid; place-items: center; background: #fff; overflow: hidden; }
    .qr img { width: 100%; height: 100%; object-fit: contain; }
    .login { min-height: 100vh; display: grid; place-items: center; padding: 18px; }
    .login .panel { width: min(420px, 100%); }
    .mobile-tabs { display: none; }
    @media (max-width: 820px) {
      .app { display: block; padding-bottom: 72px; }
      .sidebar { display: none; }
      .main { padding: 16px; }
      .topbar { align-items: flex-start; flex-direction: column; }
      .two, .details, .auth-card, .stats { grid-template-columns: 1fr; }
      .task-head { flex-direction: column; }
      .qr { width: 100%; max-width: 280px; height: auto; aspect-ratio: 1; margin: 0 auto; }
      .mobile-tabs { position: fixed; display: grid; grid-template-columns: repeat(3, 1fr); left: 0; right: 0; bottom: 0; background: #fff; border-top: 1px solid var(--line); z-index: 10; }
      .mobile-tabs button { border: 0; background: #fff; color: var(--muted); padding: 11px 4px; font-size: 13px; font-weight: 800; }
      .mobile-tabs button.active { color: var(--accent); }
    }
  </style>
</head>
<body>
  <div class="app">
    <aside class="sidebar">
      <div class="brand">百度网盘任务中心</div>
      <nav class="nav">
        <button data-page="submit" class="active">提交任务</button>
        <button data-page="tasks">任务列表</button>
        <button data-page="auth">登录状态</button>
      </nav>
      <div class="muted" id="side-status">加载中...</div>
    </aside>
    <main class="main">
      <div class="topbar">
        <div><h1 id="page-title">提交任务</h1><div class="muted" id="page-subtitle">粘贴百度网盘链接，服务器会先保存任务。</div></div>
        <div class="actions"><button class="secondary" onclick="refreshAll()">刷新</button><button class="secondary" onclick="logoutWeb()">退出网页</button></div>
      </div>

      <section id="page-submit" class="grid two">
        <div class="panel">
          <h2>自动解析</h2>
          <div class="form">
            <label>粘贴整段分享内容<textarea id="raw-input" placeholder="例如：https://pan.baidu.com/s/1w6mOjyFYn9jo4R3qawbFhA?pwd=1234 解压码: abcd"></textarea></label>
            <div class="actions"><button class="secondary" onclick="parseRaw()">自动解析</button></div>
            <div id="parse-result" class="notice">解析结果会自动填入右侧表单。</div>
          </div>
        </div>
        <div class="panel">
          <h2>提交下载任务</h2>
          <div class="form">
            <label>百度网盘链接<input id="url" placeholder="https://pan.baidu.com/s/xxxxxxx" /></label>
            <label>提取码<input id="share-code" maxlength="16" placeholder="例如 1234" /></label>
            <label>解压码<input id="extract-code" placeholder="不填则不自动解压" /></label>
            <details class="advanced">
              <summary>高级保存路径</summary>
              <div class="form">
                <label>网盘保存路径<input id="save-path" /></label>
                <label>本地保存路径<input id="local-path" /></label>
              </div>
            </details>
            <div class="actions"><button class="primary" onclick="submitTask()">提交任务</button></div>
            <div id="submit-result" class="notice">下载主机离线时，任务会先留在服务器队列中。</div>
          </div>
        </div>
      </section>

      <section id="page-tasks" style="display:none">
        <div class="stats" id="stats"></div>
        <div class="tasks" id="task-list" style="margin-top:14px"></div>
      </section>

      <section id="page-auth" class="grid">
        <div class="panel auth-card">
          <div class="qr" id="qr-box">未生成二维码</div>
          <div class="grid">
            <h2>百度网盘登录与主机状态</h2>
            <div id="auth-status" class="notice">加载中...</div>
            <div class="actions">
              <button class="primary" onclick="generateQr()">生成登录二维码</button>
              <button class="secondary" onclick="checkQr()">检查扫码状态</button>
              <button class="danger" onclick="logoutBackend()">退出百度登录</button>
            </div>
            <div id="auth-action" class="notice">二维码用于登录下载主机上的 BaiduPCS-Rust 后端。</div>
          </div>
        </div>
      </section>
    </main>
  </div>
  <nav class="mobile-tabs">
    <button data-page="submit" class="active">提交</button>
    <button data-page="tasks">任务</button>
    <button data-page="auth">登录</button>
  </nav>
  <script>
    let state = null;
    const titles = {
      submit: ["提交任务", "粘贴百度网盘链接，服务器会先保存任务。"],
      tasks: ["任务列表", "查看等待、下载、完成和解压失败状态。"],
      auth: ["登录状态", "管理百度网盘登录和下载主机状态。"]
    };
    function esc(v) { return String(v ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;"); }
    function fmtSize(b) { if (!b || b <= 0) return "0 B"; const u=["B","KB","MB","GB","TB"], i=Math.min(Math.floor(Math.log(b)/Math.log(1024)), u.length-1); return (b/Math.pow(1024,i)).toFixed(i>0?2:0)+" "+u[i]; }
    function fmtSpeed(bps) { if (!bps || bps <= 0) return "0 B/s"; if (bps >= 1048576) return (bps/1048576).toFixed(2)+" MB/s"; if (bps >= 1024) return (bps/1024).toFixed(1)+" KB/s"; return bps.toFixed(0)+" B/s"; }
    function setPage(name) {
      for (const page of ["submit", "tasks", "auth"]) document.getElementById("page-" + page).style.display = page === name ? "" : "none";
      for (const btn of document.querySelectorAll("[data-page]")) btn.classList.toggle("active", btn.dataset.page === name);
      document.getElementById("page-title").textContent = titles[name][0];
      document.getElementById("page-subtitle").textContent = titles[name][1];
    }
    document.querySelectorAll("[data-page]").forEach(btn => btn.addEventListener("click", () => setPage(btn.dataset.page)));
    async function api(url, opts = {}) {
      const resp = await fetch(url, opts);
      if (resp.status === 401) location.href = "/login";
      return await resp.json();
    }
    async function refreshAll() {
      state = await api("/api/state");
      renderDefaults(); renderStatus(); renderTasks(); renderAuth();
    }
    function renderDefaults() {
      if (!document.getElementById("save-path").value) document.getElementById("save-path").value = state.defaults.save_path || "";
      if (!document.getElementById("local-path").value) document.getElementById("local-path").value = state.defaults.local_path || "";
    }
    function renderStatus() {
      const text = `后端：${state.backend_healthy ? "在线" : "离线"}\\n百度登录：${state.backend_user_text}\\n下载主机：${state.agent_online ? "在线" : "离线"}\\n队列：${state.counts.queued} 个等待`;
      document.getElementById("side-status").textContent = `主机${state.agent_online ? "在线" : "离线"} · 等待 ${state.counts.queued}`;
      document.getElementById("auth-status").textContent = text;
    }
    function statusClass(s) { return "pill " + (s || "").toLowerCase(); }
    function statusText(s) {
      return {queued:"等待中", claimed:"已领取", running:"下载中", completed:"已完成", failed:"失败", cancelled:"已取消", stale:"等待重试"}[s] || s || "-";
    }
    function renderTasks() {
      const tasks = state.tasks || [];
      const counts = state.counts || {};
      document.getElementById("stats").innerHTML = [
        ["总任务", tasks.length], ["等待", counts.queued || 0], ["进行中", (counts.claimed || 0) + (counts.running || 0)], ["失败", counts.failed || 0]
      ].map(([k,v]) => `<div class="stat"><div class="muted">${k}</div><div class="value">${v}</div></div>`).join("");
      const wrap = document.getElementById("task-list");
      if (!tasks.length) { wrap.innerHTML = `<div class="panel muted">暂无任务。</div>`; return; }
      wrap.innerHTML = tasks.map(t => {
        const p = t.progress || {};
        const percent = Math.min(Number(p.percent || 0), 100);
        const err = t.error || t.extract_error || "";
        return `<article class="task">
          <div class="task-head"><div><div class="task-title">${esc(t.file_name || t.url)}</div><div class="muted">ID ${esc(t.id)} · 创建 ${esc(t.created_at)} · 更新 ${esc(t.updated_at)}${t.elapsed ? " · " + esc(t.elapsed) : ""}</div></div><div class="${statusClass(t.status)}">${statusText(t.status)}</div></div>
          <div class="details">
            <div class="mini"><div class="k">链接</div><div class="v">${esc(t.url)}</div></div>
            <div class="mini"><div class="k">提取码</div><div class="v">${esc(t.share_code || "-")}</div></div>
            <div class="mini"><div class="k">解压码</div><div class="v">${esc(t.extract_code || "未填写，不自动解压")}</div></div>
            <div class="mini"><div class="k">网盘路径</div><div class="v">${esc(t.save_path)}</div></div>
            <div class="mini"><div class="k">本地路径</div><div class="v">${esc(t.local_path)}</div></div>
            <div class="mini"><div class="k">解压状态</div><div class="v">${esc(t.extract_status || "未处理")}${t.extract_target ? "<br>" + esc(t.extract_target) : ""}</div></div>
          </div>
          ${t.progress ? `<div class="bar"><div class="fill" style="width:${percent}%"></div></div><div class="progress-detail">进度: ${p.file_count || "-"} 个文件 · 已下载: ${fmtSize(p.downloaded)} · 总大小: ${fmtSize(p.total)} · 速度: ${fmtSpeed(p.speed)}</div>` : ""}
          ${err ? `<div class="error">${esc(err)}</div>` : ""}
        </article>`;
      }).join("");
    }
    function renderAuth() {
      const qr = state.qr_state || {};
      document.getElementById("qr-box").innerHTML = qr.image_base64 ? `<img alt="登录二维码" src="${qr.image_base64}" />` : "未生成二维码";
    }
    async function parseRaw() {
      const data = await api("/api/parse", { method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({text: document.getElementById("raw-input").value}) });
      document.getElementById("url").value = data.url || "";
      document.getElementById("share-code").value = data.share_code || "";
      document.getElementById("extract-code").value = data.extract_code || "";
      document.getElementById("parse-result").className = data.url ? "notice ok" : "notice err";
      document.getElementById("parse-result").textContent = data.url ? "已解析并填入表单。" : "没有识别到百度网盘链接。";
    }
    async function submitTask() {
      const body = {
        url: document.getElementById("url").value.trim(),
        share_code: document.getElementById("share-code").value.trim(),
        extract_code: document.getElementById("extract-code").value.trim(),
        save_path: document.getElementById("save-path").value.trim(),
        local_path: document.getElementById("local-path").value.trim()
      };
      const data = await api("/api/tasks", { method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify(body) });
      const box = document.getElementById("submit-result");
      box.className = data.ok ? "notice ok" : "notice err";
      box.textContent = data.ok ? `已接收任务：${data.task.id}\\n下载主机离线也会保留在服务器队列。` : data.message;
      if (data.ok) await refreshAll();
    }
    async function generateQr() { const data = await api("/api/auth/qrcode/generate", {method:"POST"}); document.getElementById("auth-action").textContent = data.message; await refreshAll(); }
    async function checkQr() { const data = await api("/api/auth/qrcode/status"); document.getElementById("auth-action").textContent = data.message || "状态已刷新"; await refreshAll(); }
    async function logoutBackend() { const data = await api("/api/auth/logout", {method:"POST"}); document.getElementById("auth-action").textContent = data.message; await refreshAll(); }
    async function logoutWeb() { await api("/api/auth/logout-web", {method:"POST"}); location.href = "/login"; }
    refreshAll(); setInterval(refreshAll, 5000);
  </script>
</body>
</html>
"""


LOGIN_HTML = """
<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>登录</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f6f8fb;font-family:"Segoe UI","Microsoft YaHei",sans-serif;color:#172033}.panel{width:min(420px,calc(100% - 32px));background:#fff;border:1px solid #d9e1ea;border-radius:8px;padding:22px}label{display:grid;gap:8px;font-weight:700}input{border:1px solid #d9e1ea;border-radius:8px;padding:12px;font:inherit}button{margin-top:14px;width:100%;border:0;border-radius:8px;background:#2563eb;color:#fff;padding:12px;font-weight:800}.err{color:#b91c1c;margin-top:10px;white-space:pre-wrap}</style>
</head><body><form class="panel" method="post"><h1>百度网盘任务中心</h1><label>访问密码<input name="password" type="password" autofocus></label><button>登录</button>{% if error %}<div class="err">{{ error }}</div>{% endif %}</form></body></html>
"""


def create_dashboard_app(
    *,
    build_state_payload: Callable[[], dict[str, Any]],
    parse_text: Callable[[str], dict[str, str]],
    create_web_task: Callable[[dict[str, Any]], tuple[bool, str, dict[str, Any] | None]],
    claim_next_task: Callable[[str], dict[str, Any] | None],
    agent_heartbeat: Callable[[str, str], None],
    agent_ping: Callable[[dict[str, Any]], None],
    agent_update_task: Callable[[str, dict[str, Any]], None],
    agent_next_command: Callable[[str], dict[str, Any] | None],
    agent_finish_command: Callable[[str, dict[str, Any]], None],
    generate_login_qrcode: Callable[[], dict[str, Any]],
    poll_login_qrcode_status: Callable[[str | None, int], dict[str, Any]],
    get_backend_user: Callable[[], dict[str, Any] | None],
    logout_backend: Callable[[], tuple[bool, str]],
    web_password: str,
    secret_key: str,
    agent_token: str,
):
    if not FLASK_AVAILABLE:
        return None

    app = Flask(__name__)
    app.secret_key = secret_key

    def require_login(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not session.get("logged_in"):
                if request.path.startswith("/api/"):
                    return jsonify({"ok": False, "message": "未登录"}), 401
                return redirect("/login")
            return func(*args, **kwargs)

        return wrapper

    def require_agent(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            token = request.headers.get("X-Agent-Token", "")
            if agent_token and token != agent_token:
                return jsonify({"ok": False, "message": "agent token invalid"}), 401
            return func(*args, **kwargs)

        return wrapper

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            if request.form.get("password", "") == web_password:
                session["logged_in"] = True
                return redirect("/")
            return render_template_string(LOGIN_HTML, error="密码错误")
        return render_template_string(LOGIN_HTML, error="")

    @app.route("/")
    @require_login
    def dashboard() -> str:
        return render_template_string(APP_HTML)

    @app.route("/api/state")
    @require_login
    def api_state():
        return jsonify(build_state_payload())

    @app.route("/api/parse", methods=["POST"])
    @require_login
    def api_parse():
        payload = request.get_json(silent=True) or {}
        return jsonify(parse_text(payload.get("text", "")))

    @app.route("/api/tasks", methods=["POST"])
    @require_login
    def api_create_task():
        ok, message, task = create_web_task(request.get_json(silent=True) or {})
        return jsonify({"ok": ok, "message": message, "task": task}), 200 if ok else 400

    @app.route("/api/tasks")
    @require_login
    def api_tasks():
        return jsonify({"tasks": build_state_payload().get("tasks", [])})

    @app.route("/api/auth/qrcode/generate", methods=["POST"])
    @require_login
    def api_auth_qrcode_generate():
        try:
            data = generate_login_qrcode()
            return jsonify({"ok": True, "message": "二维码已生成", "data": data})
        except Exception as exc:
            return jsonify({"ok": False, "message": f"生成二维码失败: {exc}"}), 500

    @app.route("/api/auth/qrcode/status")
    @require_login
    def api_auth_qrcode_status():
        result = poll_login_qrcode_status(request.args.get("sign") or None, 6)
        user = get_backend_user()
        if user:
            result["message"] = f"当前已登录: {user.get('nickname') or user.get('username') or '未知用户'}"
        return jsonify(result)

    @app.route("/api/auth/logout", methods=["POST"])
    @require_login
    def api_auth_logout():
        ok, message = logout_backend()
        return jsonify({"ok": ok, "message": message})

    @app.route("/api/auth/logout-web", methods=["POST"])
    @require_login
    def api_auth_logout_web():
        session.clear()
        return jsonify({"ok": True})

    @app.route("/api/agent/config")
    @require_agent
    def api_agent_config():
        state = build_state_payload()
        return jsonify({"ok": True, "defaults": state.get("defaults", {})})

    @app.route("/api/agent/ping", methods=["POST"])
    @require_agent
    def api_agent_ping():
        agent_ping(request.get_json(silent=True) or {})
        return jsonify({"ok": True})

    @app.route("/api/agent/tasks/next")
    @require_agent
    def api_agent_next():
        worker_id = request.args.get("worker_id") or "worker"
        task = claim_next_task(worker_id)
        return jsonify({"ok": True, "task": task})

    @app.route("/api/agent/tasks/<task_id>/heartbeat", methods=["POST"])
    @require_agent
    def api_agent_heartbeat(task_id: str):
        payload = request.get_json(silent=True) or {}
        agent_heartbeat(task_id, payload.get("worker_id") or "worker")
        return jsonify({"ok": True})

    @app.route("/api/agent/tasks/<task_id>/status", methods=["POST"])
    @require_agent
    def api_agent_status(task_id: str):
        agent_update_task(task_id, request.get_json(silent=True) or {})
        return jsonify({"ok": True})

    @app.route("/api/agent/commands/next")
    @require_agent
    def api_agent_command_next():
        worker_id = request.args.get("worker_id") or "worker"
        command = agent_next_command(worker_id)
        return jsonify({"ok": True, "command": command})

    @app.route("/api/agent/commands/<command_id>/result", methods=["POST"])
    @require_agent
    def api_agent_command_result(command_id: str):
        agent_finish_command(command_id, request.get_json(silent=True) or {})
        return jsonify({"ok": True})

    return app
