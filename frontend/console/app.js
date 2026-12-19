/* Inari · 管理台前端交互
 * 文件：frontend/console/app.js
 * 版本：随 Inari 仓库统一管理
 * 依赖：浏览器 Fetch API、浏览器的 sessionStorage
 * 联动：被 frontend/console/index.html 加载；调用 /admin/api/*
 * 层级：Frontend — 管理台
 */
const $ = (sel) => document.querySelector(sel);
const pageUrl = new URL(window.location.href);
const urlToken = (pageUrl.searchParams.get("token") || "").trim();
if (urlToken) {
  sessionStorage.setItem("inari_admin_token", urlToken);
  pageUrl.searchParams.delete("token");
  window.history.replaceState({}, document.title, pageUrl.pathname + pageUrl.search + pageUrl.hash);
}
const state = { tab: "overview", token: urlToken || sessionStorage.getItem("inari_admin_token") || "" };
$("#token").value = state.token;
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v) => v === null || v === undefined ? "-" : typeof v === "object" ? JSON.stringify(v) : String(v);
const num = (n) => Number(n || 0).toLocaleString();

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const response = await fetch(`/admin/api${path}`, { ...options, headers });
  const body = await response.json().catch(() => ({ ok: false, error: "invalid response" }));
  if (!response.ok || !body.ok) throw new Error(body.error || `HTTP ${response.status}`);
  return body.data;
}

function cards(items) {
  return `<div class="cards">${items.map(([label, value]) => `<div class="card"><div class="value">${esc(fmt(value))}</div><div class="label">${esc(label)}</div></div>`).join("")}</div>`;
}
function table(headers, rows, render) {
  return `<table><thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(render).join("") || `<tr><td colspan="${headers.length}" class="muted">暂无数据</td></tr>`}</tbody></table>`;
}
function setStatus(text, isError = false) { const el = $("#status"); el.textContent = text; el.className = isError ? "error" : "muted"; }

async function renderOverview() {
  const data = await api("/overview");
  const t = data.tables || {}; const rt = data.runtime || {};
  const queues = data.queues || {};
  $("#content").innerHTML = `<h2>概览</h2>` + cards([
    ["活跃记忆", t.active_memories], ["消息", t.messages], ["摘要", t.summaries],
    ["图实体", t.graph_entities], ["活跃关系", t.active_graph_relations],
    ["待审批", t.pending_approvals], ["工具调用审计", t.tool_audit_logs], ["LLM 用量日志", t.llm_usage_logs],
  ]) + `<div class="panel"><h3>运行配置</h3><pre>${esc(JSON.stringify(rt, null, 2))}</pre></div>` +
  `<div class="panel"><h3>队列状态</h3><pre>${esc(JSON.stringify(queues, null, 2))}</pre></div>`;
}
async function renderMemories() {
  const params = new URLSearchParams();
  const scope = $("#scope")?.value?.trim(); const subject = $("#subject")?.value?.trim();
  if (scope) params.set("scope", scope); if (subject) params.set("subject_user_id", subject);
  if ($("#inactive")?.checked) params.set("include_inactive", "1");
  const rows = await api(`/memories?${params}`);
  const aliasParams = new URLSearchParams();
  if (subject) aliasParams.set("subject_user_id", subject);
  const aliases = await api(`/aliases?${aliasParams}`);
  const memoryTable = table(["scope", "用户", "类型", "内容", "置信度", "状态", "时间", ""], rows, (m) => `<tr><td>${esc(m.scope_type)}:${esc(m.scope_id)}</td><td>${esc(m.subject_user_id)}</td><td>${esc(m.kind)}</td><td>${esc(m.content)}</td><td>${Number(m.confidence).toFixed(2)}</td><td>${m.is_active ? "活跃" : "失效"}</td><td>${esc(m.created_at)}</td><td>${m.is_active ? `<button data-edit-memory="${esc(m.id)}" data-edit-scope="${esc(m.scope_type + ":" + m.scope_id)}" data-edit-content="${esc(m.content)}">编辑</button> <button class="danger" data-memory="${esc(m.id)}" data-scope="${esc(m.scope_type + ":" + m.scope_id)}">失效</button>` : ""}</td></tr>`);
  const aliasTable = table(["别名", "QQ", "来源", "置信度", ""], aliases, (a) => `<tr><td>${esc(a.alias)}</td><td>${esc(a.subject_user_id)}</td><td>${esc(a.source)}</td><td>${Number(a.confidence).toFixed(2)}</td><td><button class="danger" data-alias-delete="${esc(a.alias)}" data-alias-subject="${esc(a.subject_user_id)}">失效</button></td></tr>`);
  $("#content").innerHTML = `<h2>记忆</h2><div class="toolbar"><input id="scope" placeholder="scope 例如 group:123" value="${esc(scope)}"><input id="subject" placeholder="subject_user_id" value="${esc(subject)}"><label><input id="inactive" type="checkbox" ${$("#inactive")?.checked ? "checked" : ""}> 包含失效</label><button id="searchMemories" class="primary">查询</button><button id="reindexMemories">重建缺失向量</button></div>` + memoryTable +
    `<div class="panel"><h3>别名注册表</h3><div class="toolbar"><input id="aliasSubject" placeholder="QQ号" value="${esc(subject)}"><input id="aliasValue" placeholder="别名"><button id="saveAlias" class="primary">保存别名</button></div>` + aliasTable + `</div>`;
  $("#searchMemories").onclick = renderMemories;
  $("#reindexMemories").onclick = async () => {
    const scopeValue = $("#scope")?.value?.trim() || null;
    if (!confirm("按当前 embedding 模型重建该范围最多 50 条缺失向量？")) return;
    try {
      const r = await api("/memories/reindex", { method:"POST", body: JSON.stringify({ scope: scopeValue, limit: 50, force: false, dry_run: false }) });
      setStatus(`向量重建完成：扫描 ${r.scanned}，更新 ${r.updated}`); await renderMemories();
    } catch (e) { setStatus(e.message, true); }
  };
  document.querySelectorAll("[data-memory]").forEach(btn => btn.onclick = async () => {
    if (!confirm("确认软删除这条记忆并触发图谱同步？")) return;
    try { await api("/memories/deactivate", { method:"POST", body: JSON.stringify({ memory_id: btn.dataset.memory, scope: btn.dataset.scope }) }); await renderMemories(); setStatus("记忆已失效"); }
    catch (e) { setStatus(e.message, true); }
  });
  document.querySelectorAll("[data-edit-memory]").forEach(btn => btn.onclick = async () => {
    const next = prompt("修改记忆内容", btn.dataset.editContent || "");
    if (next === null || !next.trim()) return;
    try {
      const r = await api("/memories/update", { method:"POST", body: JSON.stringify({ memory_id: btn.dataset.editMemory, scope: btn.dataset.editScope, content: next.trim() }) });
      setStatus(`记忆已更新，向量=${r.embedding_updated ? "已重算" : "未重算"}，图谱=${r.graph_requeued ? "已排队" : "未排队"}`);
      await renderMemories();
    } catch (e) { setStatus(e.message, true); }
  });
  $("#saveAlias").onclick = async () => {
    const value = $("#aliasValue")?.value?.trim(); const target = $("#aliasSubject")?.value?.trim();
    if (!value || !target) { setStatus("请填写别名和 QQ 号", true); return; }
    try { await api("/aliases", { method:"POST", body: JSON.stringify({ alias: value, subject_user_id: target }) }); setStatus("别名已保存"); await renderMemories(); }
    catch (e) { setStatus(e.message, true); }
  };
  document.querySelectorAll("[data-alias-delete]").forEach(btn => btn.onclick = async () => {
    if (!confirm("确认停用这个别名？")) return;
    try { await api("/aliases/delete", { method:"POST", body: JSON.stringify({ alias: btn.dataset.aliasDelete, subject_user_id: btn.dataset.aliasSubject }) }); setStatus("别名已停用"); await renderMemories(); }
    catch (e) { setStatus(e.message, true); }
  });
}
async function renderTools() {
  const data = await api("/tools");
  const tools = data.tools || [];
  const servers = data.mcp_servers || [];
  const policies = data.policies || [];
  const policySample = { scope_type: "global", scope_id: "*", tool_name: (tools[0] && tools[0].name) || "echo_text", decision: "deny", require_approval: null, rate_limit_per_minute: null };
  const policyHtml = `<div class="panel"><h3>工具权限策略</h3><p class="muted">scope 支持 global/group/private/user；deny 优先。可设置强制审批与每分钟限流，留空表示跟随默认。</p>` +
    table(["scope", "scope_id", "工具", "决策", "强制审批", "每分钟限流", ""], policies, (p) => `<tr><td>${esc(p.scope_type)}</td><td>${esc(p.scope_id)}</td><td><code>${esc(p.tool_name)}</code></td><td>${esc(p.decision)}</td><td>${esc(fmt(p.require_approval))}</td><td>${esc(fmt(p.rate_limit_per_minute))}</td><td><button class="danger" data-policy-delete="${esc(p.scope_type)}" data-policy-scope="${esc(p.scope_id)}" data-policy-tool="${esc(p.tool_name)}">删除</button></td></tr>`) +
    `<textarea id="policyConfig" rows="8" placeholder="${esc(JSON.stringify(policySample, null, 2))}" style="width:100%;background:#111827;color:#e5e7eb;border:1px solid #374151;border-radius:6px;padding:10px;font-family:monospace;margin-top:8px"></textarea><div class="toolbar"><button id="savePolicy" class="primary">保存策略</button></div></div>`;
  const sample = {
    name: "local_demo",
    transport: "stdio",
    command: ["python", "-u", "/app/system/tests/integration/mock_mcp_server.py"],
    enabled: false,
    allowed_scopes: ["group", "private"]
  };
  $("#content").innerHTML = `<h2>工具 / MCP</h2>` +
    table(["工具", "分类 / 标签", "说明 / schema", "风险", "权限", "审批", "状态", ""], tools, (t) => {
      const warnings = t.metadata_warnings || [];
      const details = `<details><summary>结构化描述 / schema</summary><div><b>适用：</b>${esc(t.when_to_use || "-")}</div><div><b>不适用：</b>${esc(t.when_not_to_use || "-")}</div><div><b>返回：</b>${esc(t.returns || "-")}</div><pre>${esc(t.description_formatted || t.description || "")}</pre><pre>${esc(JSON.stringify(t.parameters_schema || {}, null, 2))}</pre></details>`;
      const warningHtml = warnings.length ? `<div class="error">元数据警告：${esc(warnings.join("; "))}</div>` : "";
      return `<tr><td><code>${esc(t.name)}</code><div class="muted">${esc(t.source)}${t.server ? " / " + esc(t.server) : ""}</div></td><td><span class="badge">${esc(t.category || "general")}</span><div class="muted">${esc((t.tags || []).join(", "))}</div></td><td><div>${esc(t.description || "")}</div><div class="muted">${esc(t.when_to_use || "")}</div>${warningHtml}${details}</td><td>${esc(t.risk)}</td><td>${t.admin_only ? "管理员" : esc((t.allowed_scopes || []).join(","))}</td><td>${t.requires_approval ? "需要" : "自动"}</td><td>${t.enabled ? '<span class="ok">启用</span>' : "停用"}</td><td><button data-tool="${esc(t.name)}" data-enabled="${!t.enabled}">${t.enabled ? "停用" : "启用"}</button></td></tr>`;
    }) +
    `<div class="panel"><h3>MCP 服务</h3><div class="toolbar"><button id="refreshMcp" class="primary">刷新 MCP</button></div>` +
    table(["服务", "来源", "传输", "地址/命令", "密钥键名", "已发现工具", "连接", "启用", ""], servers, (s) => `<tr><td><code>${esc(s.name)}</code></td><td>${esc(s.source)}</td><td>${esc(s.transport)}</td><td>${esc(s.transport === "http" ? (s.url || "") : (s.command || []).join(" "))}</td><td>${esc([...(s.env_keys || []), ...(s.header_keys || [])].join(",") || "-")}</td><td>${esc((s.registered_tools || []).join(", ") || "-")}</td><td>${esc(s.last_status || "unknown")}${s.last_error ? '<div class="error">' + esc(s.last_error) + '</div>' : ""}</td><td>${s.enabled ? '<span class="ok">启用</span>' : "停用"}</td><td class="row-actions">${s.editable ? `<button data-mcp-toggle="${esc(s.name)}" data-enabled="${!s.enabled}">${s.enabled ? "停用" : "启用"}</button><button class="danger" data-mcp-delete="${esc(s.name)}">删除</button>` : '<span class="badge">环境配置</span>'}</td></tr>`) +
    `</div><div class="panel"><h3>添加 / 更新 MCP server</h3><p class="muted">当前文本框只是示例模板，不会自动生效；必须 <code>enabled: true</code> 并点击“保存并刷新”。密钥字段只写不回显，env/headers 在列表中仅显示键名。</p><textarea id="mcpConfig" rows="12" placeholder="${esc(JSON.stringify(sample, null, 2))}" style="width:100%;background:#111827;color:#e5e7eb;border:1px solid #374151;border-radius:6px;padding:10px;font-family:monospace"></textarea><div class="toolbar"><button id="fillMcpSample">填入本地示例</button><button id="saveMcp" class="primary">保存并刷新</button></div></div>` + policyHtml;
  document.querySelectorAll("[data-tool]").forEach(btn => btn.onclick = async () => {
    try { await api("/tools/toggle", { method:"POST", body: JSON.stringify({ tool_name: btn.dataset.tool, enabled: btn.dataset.enabled === "true" }) }); await renderTools(); setStatus("工具开关已保存"); }
    catch (e) { setStatus(e.message, true); }
  });
  $("#refreshMcp").onclick = async () => { try { await api("/mcp/refresh", { method:"POST", body:"{}" }); await renderTools(); setStatus("MCP 已刷新"); } catch (e) { setStatus(e.message, true); } };
  $("#fillMcpSample").onclick = () => { $("#mcpConfig").value = JSON.stringify(sample, null, 2); };
  $("#saveMcp").onclick = async () => {
    try { const config = JSON.parse($("#mcpConfig").value); await api("/mcp/servers", { method:"POST", body: JSON.stringify(config) }); await renderTools(); setStatus("MCP server 已保存并刷新"); }
    catch (e) { setStatus(e.message, true); }
  };
  document.querySelectorAll("[data-mcp-toggle]").forEach(btn => btn.onclick = async () => {
    try { await api("/mcp/servers/toggle", { method:"POST", body: JSON.stringify({ name: btn.dataset.mcpToggle, enabled: btn.dataset.enabled === "true" }) }); await renderTools(); setStatus("MCP server 状态已保存"); }
    catch (e) { setStatus(e.message, true); }
  });
  document.querySelectorAll("[data-mcp-delete]").forEach(btn => btn.onclick = async () => {
    if (!confirm("确认删除该 MCP server 配置并卸下其工具？")) return;
    try { await api("/mcp/servers/delete", { method:"POST", body: JSON.stringify({ name: btn.dataset.mcpDelete }) }); await renderTools(); setStatus("MCP server 已删除"); }
    catch (e) { setStatus(e.message, true); }
  });
  $("#savePolicy").onclick = async () => {
    try { const policy = JSON.parse($("#policyConfig").value); await api("/tool-policies", { method:"POST", body: JSON.stringify(policy) }); await renderTools(); setStatus("工具策略已保存"); }
    catch (e) { setStatus(e.message, true); }
  };
  document.querySelectorAll("[data-policy-delete]").forEach(btn => btn.onclick = async () => {
    if (!confirm("确认删除该工具策略？")) return;
    try { await api("/tool-policies/delete", { method:"POST", body: JSON.stringify({ scope_type: btn.dataset.policyDelete, scope_id: btn.dataset.policyScope, tool_name: btn.dataset.policyTool }) }); await renderTools(); setStatus("工具策略已删除"); }
    catch (e) { setStatus(e.message, true); }
  });
}
async function renderApprovals() {
  const rows = await api("/tool-approvals?status=pending&limit=100");
  $("#content").innerHTML = `<h2>待审批工具调用</h2>` + table(["工具", "scope", "用户", "请求", "确认码", "过期", "操作"], rows, (a) => `<tr><td><code>${esc(a.tool_name)}</code><div class="muted">${esc(a.arguments_preview)}</div></td><td>${esc(a.scope_type)}:${esc(a.scope_id)}</td><td>${esc(a.user_id)}</td><td>${esc(a.request_text || "-")}</td><td><code>${esc(a.confirmation_code || "-")}</code></td><td>${esc(a.expires_at)}</td><td class="row-actions"><button class="primary" data-approve="${esc(a.id)}" data-code="${esc(a.confirmation_code || "")}">批准</button><button class="danger" data-deny="${esc(a.id)}">拒绝</button></td></tr>`);
  document.querySelectorAll("[data-approve]").forEach(btn => btn.onclick = async () => {
    try { const r = await api("/tool-approvals/approve", { method:"POST", body: JSON.stringify({ approval_id: btn.dataset.approve, confirmation_code: btn.dataset.code || null }) }); setStatus(r.reply + (r.delivered ? " 已投递" : "")); await renderApprovals(); }
    catch (e) { setStatus(e.message, true); }
  });
  document.querySelectorAll("[data-deny]").forEach(btn => btn.onclick = async () => {
    try { const r = await api("/tool-approvals/deny", { method:"POST", body: JSON.stringify({ approval_id: btn.dataset.deny }) }); setStatus(r.reply); await renderApprovals(); }
    catch (e) { setStatus(e.message, true); }
  });
}
async function renderJobs() {
  const data = await api("/jobs?limit=50");
  const block = (title, rows, cols) => `<div class="panel"><h3>${title}</h3>` + table(cols, rows, (r) => `<tr>${cols.map(c => `<td>${esc(fmt(r[c]))}</td>`).join("")}</tr>`) + `</div>`;
  $("#content").innerHTML = `<h2>任务</h2>` +
    block("Turn Jobs", data.turn_jobs || [], ["id","scope_type","scope_id","user_id","status","attempts","last_error"]) +
    block("图抽取任务", data.graph_extract_jobs || [], ["id","memory_id","status","attempts","last_error"]) +
    block("图 Outbox", data.graph_outbox || [], ["id","memory_id","status","attempts","last_error"]);
}
async function renderGraph() {
  const rows = await api("/graph/pending?limit=100");
  $("#content").innerHTML = `<h2>图谱低置信度关系</h2>` +
    table(["scope", "源实体", "关系", "目标实体", "置信度", "来源记忆", "操作"], rows, (r) => `<tr><td>${esc(r.scope)}</td><td>${esc(r.source_name)}<div class="muted">${esc(r.source_type)}</div></td><td><code>${esc(r.relation_type)}</code></td><td>${esc(r.target_name)}<div class="muted">${esc(r.target_type)}</div></td><td>${Number(r.confidence).toFixed(2)}</td><td>${esc(r.memory_content || "-")}</td><td class="row-actions"><button class="primary" data-graph-approve="${esc(r.id)}">批准</button><button class="danger" data-graph-reject="${esc(r.id)}">拒绝</button></td></tr>`);
  document.querySelectorAll("[data-graph-approve]").forEach(btn => btn.onclick = async () => {
    try { await api("/graph/review", { method:"POST", body: JSON.stringify({ relation_id: btn.dataset.graphApprove, approve: true }) }); await renderGraph(); setStatus("关系已批准并排队重新投影"); }
    catch (e) { setStatus(e.message, true); }
  });
  document.querySelectorAll("[data-graph-reject]").forEach(btn => btn.onclick = async () => {
    try { await api("/graph/review", { method:"POST", body: JSON.stringify({ relation_id: btn.dataset.graphReject, approve: false }) }); await renderGraph(); setStatus("关系已拒绝"); }
    catch (e) { setStatus(e.message, true); }
  });
}
async function renderLogs() {
  const [usage, audit, admin] = await Promise.all([api("/usage?days=7"), api("/tool-audit?limit=100"), api("/admin-audit?limit=100")]);
  $("#content").innerHTML = `<h2>日志 / 用量</h2><div class="panel"><h3>LLM 用量（近 7 天）</h3>` +
    table(["日期","阶段","调用","prompt","completion","reasoning","total","平均耗时","失败"], usage.rows || [], (r) => `<tr><td>${esc(r.day)}</td><td>${esc(r.stage)}</td><td>${esc(r.calls)}</td><td>${esc(r.prompt_tokens)}</td><td>${esc(r.completion_tokens)}</td><td>${esc(r.reasoning_tokens)}</td><td>${esc(r.total_tokens)}</td><td>${esc(r.avg_latency_ms)}</td><td>${esc(r.failures)}</td></tr>`) + `</div>` +
    `<div class="panel"><h3>工具审计</h3>` + table(["时间","工具","用户","状态","错误","耗时"], audit, (r) => `<tr><td>${esc(r.created_at)}</td><td><code>${esc(r.tool_name)}</code></td><td>${esc(r.user_id)}</td><td>${esc(r.status)}</td><td>${esc(r.error_type)}</td><td>${esc(r.latency_ms)}</td></tr>`) + `</div>` +
    `<div class="panel"><h3>管理操作审计</h3>` + table(["时间","操作者","动作","目标","状态"], admin, (r) => `<tr><td>${esc(r.created_at)}</td><td>${esc(r.actor)}</td><td>${esc(r.action)}</td><td>${esc(r.target)}</td><td>${esc(r.status)}</td></tr>`) + `</div>`;
}
async function renderConfig() {
  const [current, versions] = await Promise.all([api("/config"), api("/config-versions?limit=20")]);
  $("#content").innerHTML = `<h2>配置</h2><div class="toolbar"><button id="snapshotConfig" class="primary">创建配置快照</button></div>` +
    `<div class="panel"><h3>当前非敏感配置</h3><pre>${esc(JSON.stringify(current.config || {}, null, 2))}</pre></div>` +
    `<div class="panel"><h3>配置版本</h3>` + table(["ID","哈希","创建人","时间","操作"], versions, (v) => `<tr><td>${esc(v.id)}</td><td><code>${esc(v.version_hash.slice(0,16))}</code></td><td>${esc(v.created_by)}</td><td>${esc(v.created_at)}</td><td class="row-actions"><button data-config-diff="${esc(v.id)}">查看 diff</button><button class="danger" data-config-rollback="${esc(v.id)}">回滚工具开关/策略</button></td></tr>`) + `</div><div id="configDiff" class="panel" style="display:none"></div>`;
  $("#snapshotConfig").onclick = async () => {
    try { const s = await api("/config/snapshot", { method:"POST", body:"{}" }); setStatus("配置快照已创建 " + s.version_hash.slice(0,16)); await renderConfig(); }
    catch (e) { setStatus(e.message, true); }
  };
  document.querySelectorAll("[data-config-diff]").forEach(btn => btn.onclick = async () => {
    try { const d = await api("/config/diff?id=" + encodeURIComponent(btn.dataset.configDiff)); const box = $("#configDiff"); box.style.display = "block"; box.innerHTML = `<h3>快照 ${esc(btn.dataset.configDiff)} diff</h3><p>变化字段：${esc((d.changed || []).join(", ") || "无")}</p><pre>${esc(JSON.stringify({snapshot: d.snapshot, current: d.current}, null, 2))}</pre>`; }
    catch (e) { setStatus(e.message, true); }
  });
  document.querySelectorAll("[data-config-rollback]").forEach(btn => btn.onclick = async () => {
    if (!confirm("确认将该快照中的工具开关、工具策略和数据库 MCP server 配置回滚到当前运行配置？不会修改模型、提示词或环境来源的 MCP。")) return;
    try { const r = await api("/config/rollback", { method:"POST", body: JSON.stringify({ snapshot_id: Number(btn.dataset.configRollback) }) }); setStatus("已回滚工具开关/策略（快照 " + r.snapshot_id + "）"); await renderConfig(); }
    catch (e) { setStatus(e.message, true); }
  });
}
async function renderEvaluation() {
  const data = await api("/evaluation");
  if (!data.available) { $("#content").innerHTML = `<h2>评测</h2><p class="muted">评测报告暂未生成：${esc(data.path)}</p>`; return; }
  const r = data.report || {};
  const a = data.acceptance || {};
  $("#content").innerHTML = `<h2>评测</h2>` + cards([
    ["RAG 得分", r.rag_avg_score], ["基线得分", r.baseline_avg_score], ["RAG token", r.rag_avg_prompt_tokens], ["基线 token", r.baseline_avg_prompt_tokens], ["token 下降 %", r.prompt_token_reduction_pct], ["跨 scope 泄漏", r.leaked_out_of_scope],
  ]) + `<div class="panel"><h3>M4 验收报告</h3><pre>${esc(JSON.stringify(a, null, 2))}</pre></div>` +
  `<div class="panel"><h3>记忆评测报告</h3><pre>${esc(JSON.stringify(r, null, 2))}</pre></div>`;
}
const renderers = { overview: renderOverview, memories: renderMemories, tools: renderTools, approvals: renderApprovals, jobs: renderJobs, graph: renderGraph, logs: renderLogs, config: renderConfig, evaluation: renderEvaluation };
async function render() {
  if (!state.token) { $("#content").innerHTML = `<p class="muted">请先在右上角输入 ADMIN_API_TOKEN。</p>`; return; }
  setStatus("加载中...");
  try { await renderers[state.tab](); setStatus("已连接"); }
  catch (e) { setStatus(e.message, true); $("#content").innerHTML = `<p class="error">${esc(e.message)}</p>`; }
}
$("#connect").onclick = () => { state.token = $("#token").value.trim(); sessionStorage.setItem("inari_admin_token", state.token); render(); };
$("#refresh").onclick = render;
document.querySelectorAll("#tabs button").forEach(btn => btn.onclick = () => { state.tab = btn.dataset.tab; document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("active", b === btn)); render(); });
render();
