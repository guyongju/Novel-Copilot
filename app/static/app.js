const $ = (sel) => document.querySelector(sel);
const state = { bookId: null, threadId: null, payload: null };

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(`${res.status} ${detail}`);
  }
  return res.json();
}

function setMode() {
  api("/api/health").then((h) => {
    const b = $("#modeBadge");
    b.textContent = h.mode === "siliconflow" ? "SiliconFlow" : "mock 模式";
    b.className = "badge" + (h.mode === "siliconflow" ? " real" : "");
  }).catch(() => {});
}

async function loadBooks(selectId) {
  const books = await api("/api/books");
  const sel = $("#bookSelect");
  sel.innerHTML = books.map((b) => `<option value="${b.id}">${esc(b.title)} · ${b.id}</option>`).join("");
  if (!books.length) {
    state.bookId = null;
    $("#stats").innerHTML = `<div class="panel">还没有书。点右上角“加载演示书”，或到“导入”粘贴正文。</div>`;
    return;
  }
  const target = selectId || state.bookId || books[0].id;
  sel.value = String(target);
  state.bookId = Number(sel.value);
  await refresh();
}

async function refresh() {
  if (!state.bookId) return;
  const overview = await api(`/api/books/${state.bookId}`);
  const s = overview;
  const cards = [
    ["章节", s.chapters], ["角色", s.characters], ["设定条目", s.entities],
    ["未回收伏笔", s.open_threads], ["体检问题", s.issues], ["草稿", s.drafts],
  ];
  $("#stats").innerHTML = cards.map(([l, n]) => `<div class="stat"><div class="n">${n}</div><div class="l">${l}</div></div>`).join("");
  await Promise.all([loadEntities(), loadThreads(), loadIssues(), loadDrafts(), loadOutline()]);
}

async function loadOutline() {
  const outline = await api(`/api/books/${state.bookId}/outline`);
  $("#outlineList").innerHTML = outline.length
    ? outline.map((o) => `
      <div class="item">
        <div class="title">第 ${o.idx} 章 ${esc(o.title || "")}</div>
        <div class="meta">目标：${esc(o.goal || "-")} · 冲突：${esc(o.conflict || "-")}</div>
        <div class="meta">转折：${esc(o.turn || "-")} · 钩子：${esc(o.hook || "-")}</div>
      </div>`).join("")
    : `<div class="muted">还没有节拍卡；预写时会用默认四拍。</div>`;
}

async function addOutline() {
  if (!state.bookId) return alert("先选择一本书");
  const payload = {
    chapter_idx: Number($("#olChapter").value) || 1,
    title: $("#olTitle").value.trim(),
    goal: $("#olGoal").value.trim(),
    conflict: $("#olConflict").value.trim(),
    turn: $("#olTurn").value.trim(),
    hook: $("#olHook").value.trim(),
  };
  await api(`/api/books/${state.bookId}/outline`, { method: "POST", body: JSON.stringify(payload) });
  await loadOutline();
}

async function loadEntities() {
  const ents = await api(`/api/books/${state.bookId}/entities`);
  const typeName = { character: "角色", faction: "宗门/势力", location: "地点", skill: "功法", item: "物品" };
  $("#entities").innerHTML = ents.length
    ? ents.map((e) => `
      <div class="item">
        <div class="title">${esc(e.name)} <span class="tag">${typeName[e.type] || e.type}</span></div>
        <div class="meta">${esc(e.description || "（暂无描述）")}</div>
        <div class="meta">首次出现：第 ${e.first_chapter} 章${e.aliases && e.aliases.length ? " · 别名：" + esc(e.aliases.join("、")) : ""}</div>
      </div>`).join("")
    : `<div class="muted">还没有抽取结果，先运行一次导入/抽取。</div>`;
}

async function loadThreads() {
  const threads = await api(`/api/books/${state.bookId}/threads`);
  $("#threads").innerHTML = threads.length
    ? threads.map((t) => `
      <div class="item">
        <div class="title">${esc(t.title)} <span class="tag">${t.status === "open" ? "未回收" : t.status}</span></div>
        <div class="meta">第 ${t.setup_chapter} 章埋设 · 类型 ${esc(t.type)}</div>
      </div>`).join("")
    : `<div class="muted">还没有伏笔记录。</div>`;
}

async function loadIssues() {
  const issues = await api(`/api/books/${state.bookId}/issues`);
  $("#issues").innerHTML = issues.length
    ? issues.map((i) => `
      <div class="item">
        <div class="title"><span class="sev ${i.severity}">${i.severity}</span>${esc(i.description)}</div>
        <div class="meta">第 ${i.chapter_idx ?? "-"} 章 · ${esc(i.type)}</div>
        ${i.evidence ? `<div class="meta">证据：${esc(i.evidence)}</div>` : ""}
        ${i.suggestion ? `<div class="meta">建议：${esc(i.suggestion)}</div>` : ""}
      </div>`).join("")
    : `<div class="muted">还没有体检结果，点“运行体检”。</div>`;
}

async function loadDrafts() {
  const drafts = await api(`/api/books/${state.bookId}/drafts`);
  $("#drafts").innerHTML = drafts.length
    ? drafts.map((d) => `
      <div class="item">
        <div class="title">第 ${d.chapter_idx} 章草稿 <span class="tag">${esc(d.status)}</span><span class="tag">${d.score} 分</span></div>
        <pre class="draft">${esc(d.content)}</pre>
      </div>`).join("")
    : `<div class="muted">还没有草稿。</div>`;
}

async function submitQA() {
  if (!state.bookId) return alert("先选择一本书");
  const q = $("#qaInput").value.trim();
  if (!q) return;
  $("#qaAnswer").textContent = "检索中…";
  try {
    const r = await api(`/api/books/${state.bookId}/qa`, { method: "POST", body: JSON.stringify({ question: q }) });
    const cites = (r.citations || []).map((c) => `[ch.${c}]`).join(" ");
    $("#qaAnswer").textContent = `${r.answer}\n\n路由：${r.route}  ${cites}`;
  } catch (e) {
    $("#qaAnswer").textContent = "出错：" + e.message;
  }
}

async function runHealth() {
  if (!state.bookId) return alert("先选择一本书");
  $("#issues").innerHTML = `<div class="muted">体检中…</div>`;
  try {
    const r = await api(`/api/books/${state.bookId}/health`, { method: "POST" });
    await loadIssues();
    await refresh();
    if (!r.persisted.length) $("#issues").innerHTML = `<div class="item"><div class="title">没有发现明显问题</div></div>`;
  } catch (e) {
    $("#issues").innerHTML = `<div class="item">出错：${esc(e.message)}</div>`;
  }
}

function renderPrewrite(p) {
  const brief = p.brief || {};
  const drafts = p.drafts || [];
  const best = p.best_draft || {};
  const beats = (brief.beats || []).map((b) => `
    <div class="beat"><div>${b.idx}. ${esc(b.summary)}</div><div class="p">${esc(b.purpose || "")}</div></div>`).join("");
  const facts = (brief.facts || []).map((f) => `<span class="tag">${esc(f.entity)}${f.realm ? "·" + esc(f.realm) : ""}${f.location ? "·" + esc(f.location) : ""}${f.alive === false ? "·已死亡" : ""}</span>`).join(" ");
  const risks = (brief.risks || []).map((r) => `<div class="meta">⚠ ${esc(r)}</div>`).join("");
  const issues = (p.issues || []).map((i) => `<div class="meta"><span class="sev ${i.severity || "P2"}">${i.severity || "P2"}</span>${esc(i.description)}</div>`).join("");
  $("#preResult").innerHTML = `
    <div class="panel">
      <h2>写作 brief · 第 ${brief.chapter_idx ?? ""} 章 <span class="tag">${esc(brief.intent || "")}</span></h2>
      ${beats || `<div class="muted">没有节拍</div>`}
      <div class="meta">人物状态：${facts || "无"}</div>
      ${risks}
      <div class="meta">评分：${p.score ?? best.score ?? "-"} / 100</div>
      ${issues}
      <p class="muted">草稿只是初稿，重点看 brief 和思路。满意就保存，不满意就放弃；保存后会出现在下方草稿列表。</p>
      <div class="row" style="margin-top:12px">
        <button class="primary" onclick="resumePrewrite(true)">保存草稿</button>
        <button onclick="resumePrewrite(false)">放弃</button>
      </div>
    </div>
    <div class="panel">
      <h2>候选草稿（${drafts.length}）</h2>
      ${drafts.map((d) => `<div class="item"><div class="title">候选 ${d.seed + 1} <span class="tag">${esc(d.model)}</span><button onclick="copyDraft(this)" style="float:right;padding:2px 8px">复制</button></div><pre class="draft">${esc(d.content)}</pre></div>`).join("")}
    </div>`;
}

async function startPrewrite() {
  if (!state.bookId) return alert("先选择一本书");
  const chapter = Number($("#preChapter").value) || null;
  const intent = $("#preIntent").value.trim();
  const words = Number($("#preWords").value) || 900;
  const outlineHint = $("#preOutline").value.trim();
  $("#preResult").innerHTML = `<div class="panel muted">Planner → Writer → Reviewer 运行中…</div>`;
  try {
    const r = await api(`/api/books/${state.bookId}/prewrite`, {
      method: "POST",
      body: JSON.stringify({ chapter_idx: chapter, intent, constraints: { words, outline_hint: outlineHint } }),
    });
    if (r.status !== "awaiting_review") {
      $("#preResult").innerHTML = `<div class="panel">完成：${esc(JSON.stringify(r))}</div>`;
      return;
    }
    state.threadId = r.thread_id;
    state.payload = r.payload;
    renderPrewrite(r.payload);
  } catch (e) {
    $("#preResult").innerHTML = `<div class="panel">出错：${esc(e.message)}</div>`;
  }
}

async function resumePrewrite(approved) {
  if (!state.threadId) return;
  try {
    const r = await api(`/api/prewrite/${state.threadId}/resume`, {
      method: "POST",
      body: JSON.stringify({ approved }),
    });
    alert(approved ? "已保存到草稿列表" : "已放弃");
    state.threadId = null;
    await refresh();
  } catch (e) {
    alert("出错：" + e.message);
  }
}

function copyDraft(btn) {
  const text = btn.closest(".item").querySelector("pre").innerText;
  navigator.clipboard.writeText(text).then(() => {
    btn.textContent = "已复制";
    setTimeout(() => (btn.textContent = "复制"), 1200);
  });
}

async function loadDemo() {
  $("#demoBtn").disabled = true;
  $("#demoBtn").textContent = "抽取中…";
  try {
    const r = await api("/api/demo", { method: "POST" });
    if (r.status === "running") await waitJob(r.job_id);
    await loadBooks(r.book.id);
  } catch (e) {
    alert("演示失败：" + e.message);
  } finally {
    $("#demoBtn").disabled = false;
    $("#demoBtn").textContent = "加载演示书";
  }
}

async function waitJob(jobId) {
  while (true) {
    const j = await api(`/api/jobs/${jobId}`);
    if (j.status === "done") return j;
    if (j.status === "error") throw new Error(j.error || "抽取失败");
    await new Promise((r) => setTimeout(r, 1500));
  }
}

async function reingest() {
  if (!state.bookId) return alert("先选择一本书");
  if (!confirm("重新抽取会清空当前书的设定、伏笔、体检结果，确定吗？")) return;
  $("#reingestBtn").disabled = true;
  $("#reingestBtn").textContent = "抽取中…";
  try {
    let ing = await api(`/api/books/${state.bookId}/ingest`, { method: "POST" });
    if (ing.status === "running") ing = await waitJob(ing.job_id);
    await refresh();
    if (!(ing.stats?.entities > 0)) {
      alert("没有抽取到人物/设定：文本可能不是小说，或模型抽取失败。");
    } else {
      alert("重新抽取完成");
    }
  } catch (e) {
    alert("失败：" + e.message);
  } finally {
    $("#reingestBtn").disabled = false;
    $("#reingestBtn").textContent = "重新抽取";
  }
}

async function uploadBook() {
  const file = $("#impFile").files[0];
  if (!file) return alert("先选择一个 txt 文件");
  const fd = new FormData();
  fd.append("file", file);
  fd.append("title", $("#impTitle").value.trim());
  fd.append("author", $("#impAuthor").value.trim());
  $("#uploadBtn").disabled = true;
  $("#uploadBtn").textContent = "解析中…";
  try {
    const res = await fetch("/api/books/upload", { method: "POST", body: fd });
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).detail || detail; } catch (_) {}
      throw new Error(detail);
    }
    const created = await res.json();
    let ing = await api(`/api/books/${created.book.id}/ingest`, { method: "POST" });
    if (ing.status === "running") ing = await waitJob(ing.job_id);
    await loadBooks(created.book.id);
    document.querySelector('[data-tab="overview"]').click();
    if (!(ing.stats?.entities > 0)) {
      alert("已导入，但没有抽取到人物/设定：文本可能不是小说，或模型抽取失败。");
    }
  } catch (e) {
    alert("上传失败：" + e.message);
  } finally {
    $("#uploadBtn").disabled = false;
    $("#uploadBtn").textContent = "上传 txt 并抽取";
  }
}

async function importBook() {
  const title = $("#impTitle").value.trim() || "未命名";
  const author = $("#impAuthor").value.trim();
  const text = $("#impText").value.trim();
  if (!text) return alert("先粘贴正文");
  $("#impBtn").disabled = true;
  $("#impBtn").textContent = "处理中…";
  try {
    const created = await api("/api/books", { method: "POST", body: JSON.stringify({ title, author, text }) });
    const bookId = created.book.id;
    let ing = await api(`/api/books/${bookId}/ingest`, { method: "POST" });
    if (ing.status === "running") ing = await waitJob(ing.job_id);
    await loadBooks(bookId);
    document.querySelector('[data-tab="overview"]').click();
    if (!(ing.stats?.entities > 0)) {
      alert("已导入，但没有抽取到人物/设定：文本可能不是小说，或模型抽取失败。");
    }
  } catch (e) {
    alert("导入失败：" + e.message);
  } finally {
    $("#impBtn").disabled = false;
    $("#impBtn").textContent = "创建并抽取";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  setMode();
  document.querySelectorAll(".tabs button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tabs button").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      btn.classList.add("active");
      $(`#tab-${btn.dataset.tab}`).classList.add("active");
    });
  });
  $("#bookSelect").addEventListener("change", async (e) => {
    state.bookId = Number(e.target.value);
    await refresh();
  });
  $("#demoBtn").addEventListener("click", loadDemo);
  $("#qaBtn").addEventListener("click", submitQA);
  $("#qaInput").addEventListener("keydown", (e) => { if (e.key === "Enter") submitQA(); });
  $("#healthBtn").addEventListener("click", runHealth);
  $("#preBtn").addEventListener("click", startPrewrite);
  $("#olBtn").addEventListener("click", addOutline);
  $("#reingestBtn").addEventListener("click", reingest);
  $("#uploadBtn").addEventListener("click", uploadBook);
  $("#impFile").addEventListener("change", (e) => {
    const f = e.target.files[0];
    if (f && !$("#impTitle").value.trim()) {
      $("#impTitle").value = f.name.replace(/\.[^.]+$/, "");
    }
  });
  $("#impBtn").addEventListener("click", importBook);
  loadBooks().catch((e) => { $("#stats").innerHTML = `<div class="panel">加载失败：${esc(e.message)}</div>`; });
});
