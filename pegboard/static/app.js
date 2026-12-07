const CELL = 36;
const COLORS = [
  "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
  "#009688", "#f032e6", "#9a6324", "#469990", "#800000",
];

let state = { board: { width: 0, height: 0 }, tools: [] };
let selectedId = null;
let candidates = [];
let currentPos = null;
let preview = null;

const $ = (id) => document.getElementById(id);

async function api(path, method = "GET", body) {
  const opt = { method, headers: { "Content-Type": "application/json" } };
  if (body !== undefined) opt.body = JSON.stringify(body);
  const res = await fetch(path, opt);
  let data = {};
  try { data = await res.json(); } catch (e) { /* 忽略非 JSON 响应 */ }
  return { ok: res.ok, status: res.status, data };
}

function showMsg(text, isErr) {
  const m = $("msg");
  m.textContent = text || "";
  m.className = isErr ? "err" : "ok";
}

function toolById(id) {
  return state.tools.find((t) => t.id === id);
}

async function loadState() {
  const r = await api("/api/state");
  state = r.data;
  if (selectedId && !toolById(selectedId)) {
    selectedId = null;
    candidates = [];
    preview = null;
  }
  render();
}

async function refreshCandidates() {
  if (!selectedId) return;
  const r = await api(`/api/tools/${selectedId}/candidates`);
  if (r.ok) {
    candidates = r.data.candidates || [];
    currentPos = r.data.current || null;
  } else {
    candidates = [];
  }
}

function place(el, x, y, w, h) {
  el.style.left = x * CELL + "px";
  el.style.top = y * CELL + "px";
  el.style.width = w * CELL + "px";
  el.style.height = h * CELL + "px";
}

function pathDiv(x, y, w, h, cls) {
  // 扫掠区可能探出板顶，画的时候裁到板内
  const cy = Math.max(0, y);
  const ch = h - (cy - y);
  const d = document.createElement("div");
  if (ch <= 0) return d;
  d.className = "path " + cls;
  place(d, x, cy, w, ch);
  return d;
}

function render() {
  $("bw").value = state.board.width;
  $("bh").value = state.board.height;
  renderRulers();
  renderBoard();
  renderList();
  $("confirmBtn").disabled = !preview;
  $("cancelBtn").disabled = !preview;
}

function renderRulers() {
  const top = $("topRuler");
  const left = $("leftRuler");
  top.innerHTML = "";
  left.innerHTML = "";
  top.style.width = state.board.width * CELL + "px";
  left.style.height = state.board.height * CELL + "px";
  for (let x = 0; x < state.board.width; x++) {
    const s = document.createElement("span");
    s.textContent = x;
    s.style.left = x * CELL + "px";
    top.appendChild(s);
  }
  for (let y = 0; y < state.board.height; y++) {
    const s = document.createElement("span");
    s.textContent = y;
    s.style.top = y * CELL + "px";
    left.appendChild(s);
  }
}

function renderBoard() {
  const b = $("board");
  b.innerHTML = "";
  b.style.width = state.board.width * CELL + "px";
  b.style.height = state.board.height * CELL + "px";

  const sel = toolById(selectedId);

  // 选中工具的脱钩扫掠区（黄）
  if (sel) {
    b.appendChild(pathDiv(sel.x, sel.y - sel.lift, sel.w, sel.h + sel.lift, "path-out"));
  }
  // 试摆位置的落入扫掠区（蓝）+ 虚线预览框
  if (preview && sel) {
    b.appendChild(
      pathDiv(preview.x, preview.y - sel.lift, sel.w, sel.h + sel.lift, "path-in")
    );
    const ghost = document.createElement("div");
    ghost.className = "ghost";
    place(ghost, preview.x, preview.y, sel.w, sel.h);
    b.appendChild(ghost);
  }

  // 可换挂孔位（绿点），当前位标黄圈
  if (sel) {
    for (const c of candidates) {
      const d = document.createElement("div");
      const isCurrent = currentPos && currentPos.x === c.x && currentPos.y === c.y;
      const isPreview = preview && preview.x === c.x && preview.y === c.y;
      d.className = "dot" + (isCurrent ? " current" : "") + (isPreview ? " active" : "");
      d.style.left = c.x * CELL + CELL / 2 + "px";
      d.style.top = c.y * CELL + CELL / 2 + "px";
      d.title = `(${c.x}, ${c.y})`;
      if (!isCurrent) {
        d.onclick = (e) => {
          e.stopPropagation();
          preview = { x: c.x, y: c.y };
          showMsg(`试摆到 (${c.x}, ${c.y})，确认后生效`, false);
          render();
        };
      }
      b.appendChild(d);
    }
  }

  state.tools.forEach((t, i) => {
    const el = document.createElement("div");
    el.className = "tool" + (t.id === selectedId ? " sel" : "");
    el.style.background = COLORS[i % COLORS.length];
    place(el, t.x, t.y, t.w, t.h);
    const name = document.createElement("span");
    name.textContent = t.name;
    const lift = document.createElement("small");
    lift.textContent = `抬${t.lift}格`;
    el.appendChild(name);
    el.appendChild(lift);
    el.onclick = () => selectTool(t.id);
    b.appendChild(el);
  });
}

function renderList() {
  const ul = $("toolList");
  ul.innerHTML = "";
  state.tools.forEach((t, i) => {
    const li = document.createElement("li");
    if (t.id === selectedId) li.className = "active";
    const sw = document.createElement("span");
    sw.className = "swatch";
    sw.style.background = COLORS[i % COLORS.length];
    const meta = document.createElement("span");
    meta.className = "meta";
    meta.textContent = `${t.name} ${t.w}x${t.h} @(${t.x},${t.y}) 抬${t.lift}`;
    const pick = document.createElement("button");
    pick.textContent = "选择";
    pick.onclick = () => selectTool(t.id);
    const del = document.createElement("button");
    del.className = "danger";
    del.textContent = "删除";
    del.onclick = () => deleteTool(t.id, t.name);
    li.appendChild(sw);
    li.appendChild(meta);
    li.appendChild(pick);
    li.appendChild(del);
    ul.appendChild(li);
  });
}

async function selectTool(id) {
  if (selectedId === id) {
    selectedId = null;
    candidates = [];
    preview = null;
    showMsg("");
    render();
    return;
  }
  selectedId = id;
  preview = null;
  await refreshCandidates();
  if (candidates.length === 0) {
    showMsg("该工具当前没有可换挂的孔位（脱钩路径被挡或板面不足）", true);
  } else {
    showMsg(`共 ${candidates.length} 个可挂孔位，点击绿点试摆`, false);
  }
  render();
}

async function confirmMove() {
  if (!preview || !selectedId) return;
  const target = { ...preview };
  const r = await api(`/api/tools/${selectedId}/move`, "POST", target);
  preview = null;
  if (r.ok) {
    showMsg(`已挂到 (${target.x}, ${target.y})`, false);
  } else {
    // 确认时服务端按最新挂位重查；失败说明原因，原挂位照旧
    showMsg(`无法换挂：${r.data.error || "未知原因"}\n原挂位保持不变。`, true);
  }
  await loadState();
  await refreshCandidates();
  render();
}

async function applyBoard() {
  const r = await api("/api/board", "POST", {
    width: Number($("bw").value),
    height: Number($("bh").value),
  });
  if (r.ok) {
    showMsg("挂板尺寸已更新", false);
    await loadState();
    await refreshCandidates();
    render();
  } else {
    showMsg(r.data.error || "设置失败", true);
  }
}

async function addTool() {
  const body = {
    name: $("tn").value.trim(),
    w: Number($("tw").value),
    h: Number($("th").value),
    x: Number($("tx").value),
    y: Number($("ty").value),
    lift: Number($("tl").value),
  };
  const r = await api("/api/tools", "POST", body);
  if (r.ok) {
    showMsg(`已挂上「${body.name}」`, false);
    await loadState();
  } else {
    showMsg(r.data.error || "添加失败", true);
  }
}

async function deleteTool(id, name) {
  const r = await api(`/api/tools/${id}/delete`, "POST");
  if (r.ok) {
    showMsg(`已删除「${name}」`, false);
    await loadState();
  } else {
    showMsg(r.data.error || "删除失败", true);
  }
}

async function resetDemo() {
  selectedId = null;
  candidates = [];
  preview = null;
  await api("/api/reset", "POST");
  showMsg("已重置为示例数据", false);
  await loadState();
}

$("confirmBtn").onclick = confirmMove;
$("cancelBtn").onclick = () => {
  preview = null;
  showMsg("");
  render();
};
$("applyBoard").onclick = applyBoard;
$("addTool").onclick = addTool;
$("resetDemo").onclick = resetDemo;

loadState();
