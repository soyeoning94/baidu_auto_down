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
      --danger: #dc2626;
      --radius: 10px;
    }
    * { box-sizing: border-box; }
    html, body { margin: 0; min-height: 100%; font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; color: var(--text); background: var(--bg); }
    button, input, textarea, select { font: inherit; }
    .app { min-height: 100vh; display: grid; grid-template-columns: 232px 1fr; }
    .sidebar { background: var(--side); color: #fff; padding: 22px 16px; display: flex; flex-direction: column; gap: 18px; }
    .brand { font-size: 18px; font-weight: 700; padding: 0 8px 10px; }
    .nav { display: grid; gap: 8px; }
    .nav button { border: 0; border-radius: var(--radius); padding: 12px 14px; text-align: left; color: #cbd5e1; background: transparent; cursor: pointer; }
    .nav button.active { background: #24324a; color: #fff; }
    .main { padding: 24px; max-width: 1280px; width: 100%; }
    .topbar { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-bottom: 20px; }
    h1 { font-size: 24px; margin: 0; }
    .muted { color: var(--muted); font-size: 13px; }
    .grid { display: grid; gap: 16px; }
    .two { grid-template-columns: 1fr 1fr; }
    .panel { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); padding: 18px; }
    .panel h2 { margin: 0 0 14px; font-size: 17px; }
    .form { display: grid; gap: 13px; }
    label { display: grid; gap: 7px; font-size: 13px; font-weight: 600; }
    input, textarea, select { width: 100%; border: 1px solid var(--line); border-radius: var(--radius); padding: 11px 12px; background: #fff; color: var(--text); outline: none; }
    textarea { min-height: 120px; resize: vertical; line-height: 1.55; }
    input:focus, textarea:focus, select:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(37, 99, 235, .12); }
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
    .task-head-main { min-width: 0; flex: 1; }
    .task-head-side { display: flex; flex-direction: column; align-items: flex-end; gap: 10px; }
    .task-title { font-weight: 800; word-break: break-word; }
    .pill { white-space: nowrap; border-radius: 999px; padding: 6px 10px; font-size: 12px; font-weight: 800; background: #e2e8f0; color: #334155; }
    .pill.running, .pill.claimed, .pill.queued, .pill.stale { background: #dbeafe; color: #1d4ed8; }
    .pill.completed { background: #dcfce7; color: #166534; }
    .pill.failed, .pill.cancelled { background: #fee2e2; color: #991b1b; }
    .details { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-top: 12px; }
    .task-more { margin-top: 12px; border: 1px solid var(--line); border-radius: var(--radius); background: #fbfdff; }
    .task-more summary { cursor: pointer; list-style: none; padding: 12px 14px; font-size: 13px; font-weight: 700; color: var(--accent); }
    .task-more summary::-webkit-details-marker { display: none; }
    .task-more summary::after { content: "展开"; float: right; color: var(--muted); font-weight: 600; }
    .task-more[open] summary::after { content: "收起"; }
    .task-more-body { padding: 0 12px 12px; }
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
    .picker-input { display: grid; grid-template-columns: 1fr auto; gap: 10px; }
    .picker-input input { cursor: pointer; }
    .picker-input button { white-space: nowrap; }
    .modal-mask { position: fixed; inset: 0; background: rgba(15, 23, 42, .52); display: none; align-items: center; justify-content: center; padding: 18px; z-index: 30; }
    .modal-mask.show { display: flex; }
    .modal { width: min(760px, 100%); max-height: min(82vh, 760px); background: #fff; border-radius: 14px; border: 1px solid var(--line); display: grid; grid-template-rows: auto auto auto 1fr auto; overflow: hidden; }
    .modal-head, .modal-foot { padding: 16px 18px; border-bottom: 1px solid var(--line); background: #fff; }
    .modal-foot { border-bottom: 0; border-top: 1px solid var(--line); }
    .modal-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
    .modal-title { font-size: 17px; font-weight: 800; }
    .picker-path { padding: 0 18px 14px; color: var(--muted); font-size: 13px; word-break: break-all; }
    .picker-toolbar, .picker-create { padding: 0 18px 14px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    .picker-toolbar button, .picker-create button { border: 0; border-radius: var(--radius); padding: 9px 12px; cursor: pointer; background: var(--surface-2); }
    .picker-list { padding: 0 18px 18px; overflow: auto; display: grid; gap: 8px; }
    .picker-item { border: 1px solid var(--line); border-radius: var(--radius); padding: 12px 14px; cursor: pointer; display: flex; justify-content: space-between; gap: 10px; align-items: center; background: #fff; }
    .picker-item:hover { border-color: var(--accent); background: #f8fbff; }
    .picker-item.active { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(37, 99, 235, .12); }
    .picker-item small { color: var(--muted); display: block; margin-top: 3px; }
    .picker-empty { padding: 26px 12px; text-align: center; color: var(--muted); border: 1px dashed var(--line); border-radius: var(--radius); }
    .loading { color: var(--muted); }
    .mobile-tabs { display: none; }
    @media (max-width: 820px) {
      .app { display: block; padding-bottom: 72px; }
      .sidebar { display: none; }
      .main { padding: 16px; }
      .topbar { align-items: flex-start; flex-direction: column; }
      .two, .details, .auth-card, .stats { grid-template-columns: 1fr; }
      .task-head, .task-head-side { flex-direction: column; align-items: flex-start; }
      .qr { width: 100%; max-width: 280px; height: auto; aspect-ratio: 1; margin: 0 auto; }
      .picker-input { grid-template-columns: 1fr; }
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
            <label>粘贴整段分享内容<textarea id="raw-input" placeholder="例如：https://pan.baidu.com/s/xxxxxxx?pwd=1234 解压码: abcd"></textarea></label>
            <div class="actions"><button class="secondary" onclick="parseRaw()">自动解析</button></div>
            <div id="parse-result" class="notice">解析结果会自动填入右侧表单。</div>
          </div>
        </div>
        <div class="panel">
          <h2>提交下载任务</h2>
          <div class="form">
            <label>百度网盘链接<input id="url" placeholder="https://pan.baidu.com/s/xxxxxxx" /></label>
            <label>提取码<input id="share-code" maxlength="16" placeholder="例如 1234" /></label>
            <label>解压码<input id="extract-code" placeholder="可以不填" /></label>
            <label>是否自动解压
              <select id="auto-extract">
                <option value="false" selected>否，先只下载保存</option>
                <option value="true">是，下载后尝试自动解压</option>
              </select>
            </label>
            <label>网盘保存路径
              <div class="picker-input">
                <input id="save-path" readonly onclick="openPicker('netdisk', 'save-path', '选择网盘保存路径')" />
                <button type="button" class="secondary" onclick="openPicker('netdisk', 'save-path', '选择网盘保存路径')">选择文件夹</button>
              </div>
            </label>
            <label>本地保存路径
              <div class="picker-input">
                <input id="local-path" readonly onclick="openPicker('local', 'local-path', '选择 Ubuntu 本地保存路径')" />
                <button type="button" class="secondary" onclick="openPicker('local', 'local-path', '选择 Ubuntu 本地保存路径')">选择文件夹</button>
              </div>
            </label>
            <label>备注<textarea id="remark" placeholder="记录资源来源网页、帖子地址或补充说明，方便后续回找。"></textarea></label>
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

  <div id="picker-mask" class="modal-mask">
    <div class="modal">
      <div class="modal-head">
        <div class="modal-title" id="picker-title">选择目录</div>
        <button class="secondary" onclick="closePicker()">关闭</button>
      </div>
      <div class="picker-path" id="picker-path">当前目录：</div>
      <div class="picker-toolbar">
        <button type="button" onclick="pickerGoRoot()">返回根目录</button>
        <button type="button" onclick="pickerGoParent()">上级目录</button>
        <div class="muted" id="picker-hint">单击选中，双击进入目录。</div>
      </div>
      <div class="picker-create">
        <input id="picker-folder-name" placeholder="新建文件夹名称" />
        <button type="button" onclick="pickerCreateFolder()">新建文件夹</button>
      </div>
      <div class="picker-list" id="picker-list"></div>
      <div class="modal-foot">
        <div class="actions">
          <button class="secondary" onclick="closePicker()">取消</button>
          <button class="primary" onclick="pickerConfirm()">确定使用当前选中目录</button>
        </div>
      </div>
    </div>
  </div>

  <nav class="mobile-tabs">
    <button data-page="submit" class="active">提交</button>
    <button data-page="tasks">任务</button>
    <button data-page="auth">登录</button>
  </nav>
  <script>
    let state = null;
    let pickerState = null;
    const titles = {
      submit: ["提交任务", "粘贴百度网盘链接，服务器会先保存任务。"],
      tasks: ["任务列表", "查看等待、下载、完成和解压状态。"],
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
      if (resp.status === 401) {
        location.href = "/login";
        throw new Error("未登录");
      }
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.message || "请求失败");
      return data;
    }

    async function refreshAll() {
      try {
        state = await api("/api/state");
        renderDefaults();
        renderStatus();
        renderTasks();
        renderAuth();
      } catch (err) {
        console.error(err);
      }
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
      ].map(([k, v]) => `<div class="stat"><div class="muted">${k}</div><div class="value">${v}</div></div>`).join("");

      const wrap = document.getElementById("task-list");
      if (!tasks.length) {
        wrap.innerHTML = '<div class="panel muted">暂无任务。</div>';
        return;
      }

      wrap.innerHTML = tasks.map(t => {
        const p = t.progress || {};
        const percent = Math.min(Number(p.percent || 0), 100);
        const err = t.error || t.extract_error || "";
        const extractLabel = t.auto_extract ? "开启" : "关闭";
        const remarkHtml = t.remark ? esc(t.remark) : "未填写";
        return `<article class="task">
          <div class="task-head">
            <div class="task-head-main">
              <div class="task-title">${esc(t.file_name || t.url)}</div>
              <div class="muted">ID ${esc(t.id)} · 创建 ${esc(t.created_at)} · 更新 ${esc(t.updated_at)}${t.elapsed ? " · " + esc(t.elapsed) : ""}</div>
            </div>
            <div class="task-head-side">
              <div class="${statusClass(t.status)}">${statusText(t.status)}</div>
              <button class="danger" type="button" onclick='deleteTask(${JSON.stringify(t.id)})'>删除任务</button>
            </div>
          </div>
          <details class="task-more">
            <summary>查看任务详情</summary>
            <div class="task-more-body">
              <div class="details">
                <div class="mini"><div class="k">链接</div><div class="v">${esc(t.url)}</div></div>
                <div class="mini"><div class="k">提取码</div><div class="v">${esc(t.share_code || "-")}</div></div>
                <div class="mini"><div class="k">解压码</div><div class="v">${esc(t.extract_code || "-")}</div></div>
                <div class="mini"><div class="k">自动解压</div><div class="v">${extractLabel}</div></div>
                <div class="mini"><div class="k">网盘路径</div><div class="v">${esc(t.save_path)}</div></div>
                <div class="mini"><div class="k">本地路径</div><div class="v">${esc(t.local_path)}</div></div>
                <div class="mini"><div class="k">解压状态</div><div class="v">${esc(t.extract_status || "未处理")}${t.extract_target ? "<br>" + esc(t.extract_target) : ""}</div></div>
                <div class="mini"><div class="k">备注</div><div class="v">${remarkHtml}</div></div>
              </div>
            </div>
          </details>
          ${t.progress ? `<div class="bar"><div class="fill" style="width:${percent}%"></div></div><div class="progress-detail">进度: ${p.file_count || "-"} 个文件 · 已下载: ${fmtSize(p.downloaded)} · 总大小: ${fmtSize(p.total)} · 速度: ${fmtSpeed(p.speed)}</div>` : ""}
          ${err ? `<div class="error">${esc(err)}</div>` : ""}
        </article>`;
      }).join("");
    }

    async function deleteTask(taskId) {
      if (!taskId) return;
      if (!confirm(`确认删除任务 ${taskId} 吗？`)) return;
      try {
        await api(`/api/tasks/${encodeURIComponent(taskId)}`, {method: "DELETE"});
        await refreshAll();
      } catch (err) {
        alert(err.message || "删除失败");
      }
    }

    function renderAuth() {
      const qr = state.qr_state || {};
      document.getElementById("qr-box").innerHTML = qr.image_base64 ? `<img alt="登录二维码" src="${qr.image_base64}" />` : "未生成二维码";
    }

    async function parseRaw() {
      const result = document.getElementById("parse-result");
      try {
        const data = await api("/api/parse", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({text: document.getElementById("raw-input").value})
        });
        document.getElementById("url").value = data.url || "";
        document.getElementById("share-code").value = data.share_code || "";
        document.getElementById("extract-code").value = data.extract_code || "";
        result.className = data.url ? "notice ok" : "notice err";
        result.textContent = data.url ? "已解析并填入表单。" : "没有识别到百度网盘链接。";
      } catch (err) {
        result.className = "notice err";
        result.textContent = err.message || "解析失败";
      }
    }

    async function submitTask() {
      const box = document.getElementById("submit-result");
      const body = {
        url: document.getElementById("url").value.trim(),
        share_code: document.getElementById("share-code").value.trim(),
        extract_code: document.getElementById("extract-code").value.trim(),
        auto_extract: document.getElementById("auto-extract").value === "true",
        save_path: document.getElementById("save-path").value.trim(),
        local_path: document.getElementById("local-path").value.trim(),
        remark: document.getElementById("remark").value.trim()
      };
      try {
        const data = await api("/api/tasks", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(body)
        });
        box.className = "notice ok";
        box.textContent = `已接收任务：${data.task.id}\\n下载主机离线也会保留在服务器队列。`;
        await refreshAll();
      } catch (err) {
        box.className = "notice err";
        box.textContent = err.message || "提交失败";
      }
    }

    async function openPicker(kind, targetId, title) {
      pickerState = {
        kind,
        targetId,
        title,
        selectedPath: document.getElementById(targetId).value.trim() || (state && state.defaults ? state.defaults[targetId === "save-path" ? "save_path" : "local_path"] : "")
      };
      document.getElementById("picker-title").textContent = title;
      document.getElementById("picker-folder-name").value = "";
      document.getElementById("picker-mask").classList.add("show");
      await loadPicker(pickerState.selectedPath);
    }

    async function loadPicker(path) {
      if (!pickerState) return;
      const list = document.getElementById("picker-list");
      list.innerHTML = '<div class="loading">正在加载目录...</div>';
      try {
        const endpoint = pickerState.kind === "netdisk" ? "/api/picker/netdisk" : "/api/picker/local";
        const result = await api(`${endpoint}?path=${encodeURIComponent(path || "")}`);
        const data = result.data;
        pickerState.path = data.path;
        pickerState.parentPath = data.parent_path;
        pickerState.rootPath = data.root_path || data.path;
        pickerState.rootLabel = data.root_label || "根目录";
        pickerState.entries = data.entries || [];
        pickerState.selectedPath = data.path;
        renderPicker();
      } catch (err) {
        list.innerHTML = `<div class="picker-empty">${esc(err.message || "读取目录失败")}</div>`;
      }
    }

    function renderPicker() {
      if (!pickerState) return;
      document.getElementById("picker-path").textContent = `当前目录：${pickerState.path || ""}`;
      const list = document.getElementById("picker-list");
      if (!pickerState.entries.length) {
        list.innerHTML = '<div class="picker-empty">当前目录下暂无可选文件夹。</div>';
        return;
      }
      list.innerHTML = pickerState.entries.map(entry => `
        <div class="picker-item ${pickerState.selectedPath === entry.path ? "active" : ""}" onclick='pickerSelect(${JSON.stringify(entry.path)})' ondblclick='pickerOpen(${JSON.stringify(entry.path)})'>
          <div>
            <strong>${esc(entry.name)}</strong>
            <small>${esc(entry.path)}</small>
          </div>
          <span class="muted">进入</span>
        </div>
      `).join("");
    }

    function pickerSelect(path) {
      if (!pickerState) return;
      pickerState.selectedPath = path;
      renderPicker();
    }

    async function pickerOpen(path) {
      if (!pickerState) return;
      await loadPicker(path);
    }

    async function pickerGoParent() {
      if (!pickerState) return;
      if (!pickerState.parentPath) return;
      await loadPicker(pickerState.parentPath);
    }

    async function pickerGoRoot() {
      if (!pickerState) return;
      await loadPicker(pickerState.rootPath || "");
    }

    async function pickerCreateFolder() {
      if (!pickerState) return;
      const folderName = document.getElementById("picker-folder-name").value.trim();
      if (!folderName) return;
      try {
        const endpoint = pickerState.kind === "netdisk" ? "/api/picker/netdisk/folder" : "/api/picker/local/folder";
        await api(endpoint, {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({parent_path: pickerState.path, folder_name: folderName})
        });
        document.getElementById("picker-folder-name").value = "";
        await loadPicker(pickerState.path);
      } catch (err) {
        alert(err.message || "新建文件夹失败");
      }
    }

    function pickerConfirm() {
      if (!pickerState) return;
      document.getElementById(pickerState.targetId).value = pickerState.selectedPath || pickerState.path || "";
      closePicker();
    }

    function closePicker() {
      pickerState = null;
      document.getElementById("picker-mask").classList.remove("show");
    }

    async function generateQr() {
      const data = await api("/api/auth/qrcode/generate", {method: "POST"});
      document.getElementById("auth-action").textContent = data.message;
      await refreshAll();
    }

    async function checkQr() {
      const data = await api("/api/auth/qrcode/status");
      document.getElementById("auth-action").textContent = data.message || "状态已刷新";
      await refreshAll();
    }

    async function logoutBackend() {
      const data = await api("/api/auth/logout", {method: "POST"});
      document.getElementById("auth-action").textContent = data.message;
      await refreshAll();
    }

    async function logoutWeb() {
      await api("/api/auth/logout-web", {method: "POST"});
      location.href = "/login";
    }

    refreshAll();
    setInterval(refreshAll, 5000);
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
    delete_web_task: Callable[[str], tuple[bool, str]],
    list_netdisk_dirs: Callable[[str | None], dict[str, Any]],
    create_netdisk_dir: Callable[[str, str], dict[str, Any]],
    list_local_dirs: Callable[[str | None], dict[str, Any]],
    create_local_dir: Callable[[str, str], dict[str, Any]],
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

    @app.route("/api/tasks/<task_id>", methods=["DELETE"])
    @require_login
    def api_delete_task(task_id: str):
        ok, message = delete_web_task(task_id)
        return jsonify({"ok": ok, "message": message}), 200 if ok else 400

    @app.route("/api/picker/netdisk")
    @require_login
    def api_picker_netdisk():
        try:
            return jsonify({"ok": True, "data": list_netdisk_dirs(request.args.get("path") or None)})
        except Exception as exc:
            return jsonify({"ok": False, "message": str(exc)}), 400

    @app.route("/api/picker/netdisk/folder", methods=["POST"])
    @require_login
    def api_picker_netdisk_folder():
        payload = request.get_json(silent=True) or {}
        try:
            data = create_netdisk_dir(str(payload.get("parent_path") or "/"), str(payload.get("folder_name") or ""))
            return jsonify({"ok": True, "data": data})
        except Exception as exc:
            return jsonify({"ok": False, "message": str(exc)}), 400

    @app.route("/api/picker/local")
    @require_login
    def api_picker_local():
        try:
            return jsonify({"ok": True, "data": list_local_dirs(request.args.get("path") or None)})
        except Exception as exc:
            return jsonify({"ok": False, "message": str(exc)}), 400

    @app.route("/api/picker/local/folder", methods=["POST"])
    @require_login
    def api_picker_local_folder():
        payload = request.get_json(silent=True) or {}
        try:
            data = create_local_dir(str(payload.get("parent_path") or ""), str(payload.get("folder_name") or ""))
            return jsonify({"ok": True, "data": data})
        except Exception as exc:
            return jsonify({"ok": False, "message": str(exc)}), 400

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
