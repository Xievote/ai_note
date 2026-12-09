/* AI 笔记前端：原生 fetch + contenteditable，无构建依赖 */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const state = {
  view: 'all',          // all | dir | memos
  dirId: null,
  dirs: [],
  notes: [],
  settings: null,
  summaries: [],
  activeSummary: null,
  current: null,        // 当前编辑的笔记；null 表示新建
  newDirId: null,
  clearKey: false,
};

let savedRange = null;
let toastTimer = null;

/* ---------------- 通用工具 ---------------- */
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[c]);
}
function localISO(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
function fmtDT(s) { return s ? String(s).slice(0, 16).replace('T', ' ') : ''; }
function toast(msg, type = 'ok') {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'toast show' + (type === 'err' ? ' err' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.className = 'toast'; }, 2800);
}
function showModal(id) { $('#' + id).classList.remove('hidden'); }
function closeModal(id) { $('#' + id).classList.add('hidden'); }

async function api(path, opts = {}) {
  const { method = 'GET', body = null } = opts;
  const init = { method, headers: {} };
  if (body !== null) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  let res;
  try { res = await fetch(path, init); }
  catch (e) { throw new Error('无法连接后端服务：' + e.message); }
  if (!res.ok) {
    let msg = 'HTTP ' + res.status;
    try {
      const j = await res.json();
      if (j.detail) msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
    } catch (_) { /* ignore */ }
    throw new Error(msg);
  }
  if (res.status === 204) return null;
  return res.json();
}

function mdToHtml(md) {
  const inline = t => esc(t)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/`(.+?)`/g, '<code>$1</code>');
  const out = [];
  let inUl = false;
  const close = () => { if (inUl) { out.push('</ul>'); inUl = false; } };
  for (const raw of (md || '').split('\n')) {
    const s = raw.trim();
    if (!s) { close(); continue; }
    if (/^###\s/.test(s)) { close(); out.push('<h4>' + inline(s.replace(/^###\s/, '')) + '</h4>'); }
    else if (/^##\s/.test(s)) { close(); out.push('<h3>' + inline(s.replace(/^##\s/, '')) + '</h3>'); }
    else if (/^#\s/.test(s)) { close(); out.push('<h2>' + inline(s.replace(/^#\s/, '')) + '</h2>'); }
    else if (/^[-*•]\s/.test(s)) { if (!inUl) { out.push('<ul>'); inUl = true; } out.push('<li>' + inline(s.replace(/^[-*•]\s/, '')) + '</li>'); }
    else if (/^\d+[.、]\s/.test(s)) { if (!inUl) { out.push('<ul>'); inUl = true; } out.push('<li>' + inline(s.replace(/^\d+[.、]\s*/, '')) + '</li>'); }
    else { close(); out.push('<p>' + inline(s) + '</p>'); }
  }
  close();
  return out.join('') || '<p>（空）</p>';
}

function flatDirs() {
  const out = [];
  const walk = (nodes) => nodes.forEach(d => { out.push(d); if (d.children && d.children.length) walk(d.children); });
  walk(state.dirs);
  return out;
}
function dirName(id) {
  if (id == null) return '随记';
  const d = flatDirs().find(x => x.id === id);
  return d ? d.name : '已删除目录';
}

/* ---------------- 数据加载 ---------------- */
async function refresh() {
  const [dirs, settings, memos, all] = await Promise.all([
    api('/api/directories'), api('/api/settings'), api('/api/memos'), api('/api/notes')
  ]);
  state.dirs = dirs;
  state.settings = settings;
  $('#countAll').textContent = all.length;
  $('#countMemos').textContent = memos.length;
  updateHint();
  renderDirs();
  fillSelects();
  updateViewHeader();
  await loadNotes();
}

function updateHint() {
  const s = state.settings;
  if (!s) return;
  $('#modelHint').textContent = `模型：${s.provider}${s.api_key_set ? ' · Key 已配置' : ' · 未配置 Key'}`;
}

function updateViewHeader() {
  const map = {
    all: ['全部笔记', '所有笔记按最近编辑时间排序'],
    memos: ['随记', '没有归类的随手记录，统一展示在这里'],
    dir: [dirName(state.dirId), '当前目录下的笔记，可在编辑器中随时移动到其他目录']
  };
  const [t, sub] = map[state.view];
  $('#viewTitle').textContent = t;
  $('#viewSub').textContent = sub;
  $$('.nav-item[data-view]').forEach(b => b.classList.toggle('active', b.dataset.view === state.view));
}

async function loadNotes() {
  const kw = encodeURIComponent($('#searchInput').value.trim());
  let url;
  if (state.view === 'memos') url = `/api/memos?keyword=${kw}`;
  else if (state.view === 'dir') url = `/api/notes?directory_id=${state.dirId}&keyword=${kw}`;
  else url = `/api/notes?keyword=${kw}`;
  state.notes = await api(url);
  renderNotes();
}

function renderNotes() {
  const box = $('#noteList');
  box.innerHTML = '';
  $('#emptyState').classList.toggle('hidden', state.notes.length > 0);
  for (const n of state.notes) {
    const card = document.createElement('article');
    card.className = 'note-card glass';
    card.innerHTML = `
      <div class="card-top">
        <span class="card-tag">${esc(dirName(n.directory_id))}</span>
        <span class="card-date">${esc(fmtDT(n.updated_at))}</span>
      </div>
      <h3>${esc(n.title)}</h3>
      <p class="card-preview">${esc(n.preview || '（暂无文字内容）')}</p>
      <div class="card-foot"><button class="link-btn">打开编辑 →</button></div>`;
    $('.link-btn', card).onclick = () => openNote(n.id);
    box.appendChild(card);
  }
}

/* ---------------- 目录树 ---------------- */
function renderDirs() {
  const root = $('#dirTree');
  root.innerHTML = '';
  if (!state.dirs.length) {
    root.innerHTML = '<p class="tree-empty">还没有目录，点右上角 ＋ 新建一级目录</p>';
    return;
  }
  const walk = (nodes, container) => {
    for (const d of nodes) {
      const wrap = document.createElement('div');
      wrap.className = 'tree-node';
      const row = document.createElement('div');
      row.className = 'tree-row' + (state.view === 'dir' && state.dirId === d.id ? ' selected' : '');
      row.style.paddingLeft = (6 + (d.level - 1) * 13) + 'px';
      const addBtn = d.level < 3 ? '<button data-act="add" title="新建子目录">＋</button>' : '';
      row.innerHTML = `
        <span class="tree-caret">${d.children && d.children.length ? '▾' : '·'}</span>
        <span class="tree-name">${esc(d.name)}</span>
        <span class="tree-count">${d.note_count}</span>`;
      const ops = document.createElement('span');
      ops.className = 'tree-ops';
      ops.innerHTML = addBtn +
        '<button data-act="rename" title="重命名">✎</button>' +
        '<button data-act="del" title="删除">🗑</button>';
      row.appendChild(ops);
      wrap.appendChild(row);

      row.onclick = (e) => {
        if (e.target.closest('.tree-ops')) return;
        state.view = 'dir'; state.dirId = d.id;
        renderDirs(); updateViewHeader(); loadNotes().catch(err => toast(err.message, 'err'));
      };
      $$('button', ops).forEach(b => b.onclick = (e) => {
        e.stopPropagation();
        dirAction(b.dataset.act, d);
      });

      if (d.children && d.children.length) {
        const ch = document.createElement('div');
        ch.className = 'tree-children';
        walk(d.children, ch);
        wrap.appendChild(ch);
      }
      container.appendChild(wrap);
    }
  };
  walk(state.dirs, root);
}

async function dirAction(act, d) {
  try {
    if (act === 'add') {
      const name = prompt('新建子目录名称：');
      if (!name || !name.trim()) return;
      await api('/api/directories', { method: 'POST', body: { name: name.trim(), parent_id: d.id } });
      toast('子目录已创建');
    } else if (act === 'rename') {
      const name = prompt('重命名目录：', d.name);
      if (!name || !name.trim()) return;
      await api(`/api/directories/${d.id}`, { method: 'PUT', body: { name: name.trim() } });
      toast('已重命名');
    } else if (act === 'del') {
      if (!confirm(`删除目录「${d.name}」及其子目录？\n目录下的笔记不会删除，会自动转为随记。`)) return;
      await api(`/api/directories/${d.id}`, { method: 'DELETE' });
      if (state.view === 'dir') { state.view = 'all'; state.dirId = null; }
      toast('目录已删除');
    }
    await refresh();
  } catch (e) { toast('操作失败：' + e.message, 'err'); }
}

/* ---------------- 下拉框填充 ---------------- */
function fillSelects() {
  const dirOptions = '<option value="">随记（无目录）</option>' +
    flatDirs().map(d => `<option value="${d.id}">${'　'.repeat(d.level - 1)}${esc(d.name)}</option>`).join('');
  ['moveDirSelect', 'sumTargetDir'].forEach(id => {
    const el = $('#' + id);
    const prev = el.value;
    el.innerHTML = dirOptions;
    if (prev && Array.from(el.options).some(o => o.value === prev)) el.value = prev;
  });

  const providers = (state.settings && state.settings.providers) || [];
  const pOpts = providers.map(p => `<option value="${esc(p.key)}">${esc(p.label)}</option>`).join('');
  ['sumProvider', 'setProvider'].forEach(id => {
    const el = $('#' + id);
    const prev = el.value;
    el.innerHTML = pOpts;
    if (prev && Array.from(el.options).some(o => o.value === prev)) el.value = prev;
    else if (state.settings) el.value = id === 'setProvider' ? state.settings.provider : (state.settings.provider || 'openai');
  });
}

/* ---------------- 编辑器 ---------------- */
function openNote(id) { return loadNote(id); }

async function loadNote(id) {
  try {
    const n = await api('/api/notes/' + id);
    state.current = n;
    $('#noteTitle').value = n.title;
    $('#editor').innerHTML = n.content || '';
    $('#moveDirSelect').value = n.directory_id == null ? '' : String(n.directory_id);
    $('#editorStatus').textContent = '已加载 · ' + fmtDT(n.updated_at);
    showModal('editorModal');
    setTimeout(() => $('#editor').focus(), 40);
  } catch (e) { toast('打开失败：' + e.message, 'err'); }
}

function newNote(asMemo) {
  state.current = null;
  state.newDirId = asMemo ? null : (state.view === 'dir' ? state.dirId : null);
  $('#noteTitle').value = asMemo ? '随手记' : '';
  $('#editor').innerHTML = '';
  $('#moveDirSelect').value = state.newDirId == null ? '' : String(state.newDirId);
  $('#editorStatus').textContent = asMemo ? '新建随记 · 未保存' : '新建笔记 · 未保存';
  showModal('editorModal');
  setTimeout(() => $('#noteTitle').focus(), 40);
}

async function saveNote() {
  const title = $('#noteTitle').value.trim() || '无标题笔记';
  const content = $('#editor').innerHTML;
  const v = $('#moveDirSelect').value;
  const dirId = v === '' ? null : Number(v);
  try {
    if (state.current) {
      state.current = await api(`/api/notes/${state.current.id}`, {
        method: 'PUT', body: { title, content }
      });
      if (state.current.directory_id !== dirId) {
        await api(`/api/notes/${state.current.id}/move`, {
          method: 'PATCH', body: { directory_id: dirId }
        });
      }
    } else {
      state.current = await api('/api/notes', {
        method: 'POST', body: { title, content, directory_id: dirId }
      });
    }
    $('#editorStatus').textContent = '已保存 · ' + fmtDT(state.current.updated_at);
    toast('笔记已保存');
    await refresh();
  } catch (e) { toast('保存失败：' + e.message, 'err'); }
}

async function deleteNote() {
  if (!state.current) { closeModal('editorModal'); return; }
  if (!confirm('确定删除这篇笔记？此操作不可撤销。')) return;
  try {
    await api(`/api/notes/${state.current.id}`, { method: 'DELETE' });
    state.current = null;
    closeModal('editorModal');
    toast('笔记已删除');
    await refresh();
  } catch (e) { toast('删除失败：' + e.message, 'err'); }
}

async function insertImage(file) {
  const fd = new FormData();
  fd.append('file', file);
  try {
    const res = await fetch('/api/upload', { method: 'POST', body: fd });
    if (!res.ok) throw new Error(await res.text());
    const j = await res.json();
    $('#editor').focus();
    document.execCommand('insertImage', false, j.url);
    toast('图片已插入');
  } catch (e) { toast('图片上传失败：' + e.message, 'err'); }
}

/* ---------------- AI 总结 ---------------- */
function setRange(days) {
  const end = new Date();
  const start = new Date();
  start.setDate(end.getDate() - (days - 1));
  $('#sumStart').value = localISO(start);
  $('#sumEnd').value = localISO(end);
  $$('.range-chip').forEach(c => c.classList.toggle('active', Number(c.dataset.days) === days));
}

function renderSummaryResult(s) {
  $('#summaryPlaceholder').classList.add('hidden');
  $('#summaryResultBox').classList.remove('hidden');
  $('#sumMeta').innerHTML =
    `<b>${esc(String(s.range_start).slice(0, 10))} ~ ${esc(String(s.range_end).slice(0, 10))}</b>` +
    ` · 覆盖 ${s.note_count} 篇 · ${esc(s.provider)} / ${esc(s.model)} · ${s.auto_generated ? '自动' : '手动'}生成`;
  $('#sumContent').innerHTML = mdToHtml(s.content);
}

async function loadSummaryHistory() {
  try {
    state.summaries = await api('/api/summaries?limit=30');
    const box = $('#summaryHistory');
    if (!state.summaries.length) { box.innerHTML = '<p class="hint">暂无总结记录</p>'; return; }
    box.innerHTML = state.summaries.map(s =>
      `<div class="history-item" data-id="${s.id}"><b>${esc(String(s.range_start).slice(0, 10))} ~ ${esc(String(s.range_end).slice(0, 10))}</b>` +
      `${s.note_count} 篇 · ${esc(s.provider)} · ${s.auto_generated ? '自动' : '手动'}</div>`
    ).join('');
    $$('#summaryHistory .history-item').forEach(el => el.onclick = async () => {
      try {
        const s = await api('/api/summaries/' + el.dataset.id);
        state.activeSummary = s;
        renderSummaryResult(s);
      } catch (e) { toast('加载失败：' + e.message, 'err'); }
    });
  } catch (e) { toast('历史加载失败：' + e.message, 'err'); }
}

async function runSummary() {
  const btn = $('#btnRunSummary');
  btn.disabled = true; btn.textContent = '总结中，请稍候…';
  try {
    const body = {
      start: $('#sumStart').value,
      end: $('#sumEnd').value,
      provider: $('#sumProvider').value || undefined,
      model: $('#sumModel').value.trim() || undefined
    };
    const s = await api('/api/summaries', { method: 'POST', body });
    state.activeSummary = s;
    renderSummaryResult(s);
    await loadSummaryHistory();
    toast('总结完成');
  } catch (e) { toast('总结失败：' + e.message, 'err'); }
  finally { btn.disabled = false; btn.textContent = '✨ 立即总结'; }
}

async function openSummary() {
  showModal('summaryModal');
  setRange(1);
  await loadSummaryHistory();
}

/* ---------------- 设置 ---------------- */
function openSettings() {
  const s = state.settings;
  if (!s) return;
  $('#setProvider').value = s.provider;
  $('#setApiKey').value = '';
  $('#setApiKey').placeholder = s.api_key_set ? `已保存 ${s.api_key_masked}（留空不修改）` : '粘贴你的 API Key';
  $('#setBaseUrl').value = s.base_url || '';
  $('#setModel').value = s.model || '';
  $('#testResult').textContent = '填写 Key 后可先测试是否可用';
  state.clearKey = false;
  applyProviderHints();
  showModal('settingsModal');
}

function applyProviderHints() {
  const s = state.settings;
  if (!s || !s.providers) return;
  const p = s.providers.find(x => x.key === $('#setProvider').value);
  if (p) {
    $('#setBaseUrl').placeholder = p.base_url;
    $('#setModel').placeholder = p.model;
  }
}

async function saveSettings() {
  const body = {
    provider: $('#setProvider').value,
    api_key: $('#setApiKey').value.trim(),
    base_url: $('#setBaseUrl').value.trim(),
    model: $('#setModel').value.trim(),
    clear_api_key: state.clearKey
  };
  try {
    state.settings = await api('/api/settings', { method: 'PUT', body });
    state.clearKey = false;
    updateHint();
    closeModal('settingsModal');
    toast('设置已保存');
  } catch (e) { toast('保存失败：' + e.message, 'err'); }
}

async function testConnection() {
  const btn = $('#btnTestConn');
  btn.disabled = true; btn.textContent = '测试中…';
  $('#testResult').textContent = '正在请求模型…';
  try {
    const r = await api('/api/settings/test', {
      method: 'POST',
      body: {
        provider: $('#setProvider').value,
        api_key: $('#setApiKey').value.trim() || undefined,
        base_url: $('#setBaseUrl').value.trim() || undefined,
        model: $('#setModel').value.trim() || undefined
      }
    });
    $('#testResult').textContent = r.ok
      ? `✅ ${r.message}（模型回复：${r.data && r.data.reply ? r.data.reply : 'OK'}）`
      : `❌ ${r.message}`;
  } catch (e) { $('#testResult').textContent = '❌ ' + e.message; }
  finally { btn.disabled = false; btn.textContent = '🔌 测试连接'; }
}

/* ---------------- 事件绑定 ---------------- */
function bindEvents() {
  // 视图切换
  $$('.nav-item[data-view]').forEach(b => b.onclick = () => {
    state.view = b.dataset.view;
    state.dirId = null;
    renderDirs(); updateViewHeader();
    loadNotes().catch(e => toast(e.message, 'err'));
  });
  $('#btnNewRoot').onclick = async () => {
    const name = prompt('新建一级目录名称：');
    if (!name || !name.trim()) return;
    try {
      await api('/api/directories', { method: 'POST', body: { name: name.trim(), parent_id: null } });
      toast('目录已创建'); await refresh();
    } catch (e) { toast('创建失败：' + e.message, 'err'); }
  };
  $('#btnNewNote').onclick = () => newNote(false);
  $('#btnNewMemo').onclick = () => newNote(true);
  $('#btnSummary').onclick = openSummary;
  $('#btnSettings').onclick = openSettings;
  let searchTimer = null;
  $('#searchInput').oninput = () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => loadNotes().catch(e => toast(e.message, 'err')), 250);
  };

  // 编辑器
  $('#btnSaveNote').onclick = saveNote;
  $('#btnDeleteNote').onclick = deleteNote;
  $$('.toolbar [data-cmd]').forEach(b => b.addEventListener('mousedown', e => {
    e.preventDefault();
    $('#editor').focus();
    document.execCommand(b.dataset.cmd, false, null);
  }));
  document.addEventListener('selectionchange', () => {
    const sel = window.getSelection();
    if (sel.rangeCount && $('#editor').contains(sel.anchorNode)) {
      savedRange = sel.getRangeAt(0).cloneRange();
    }
  });
  $('#fontSize').addEventListener('change', e => {
    if (!e.target.value) return;
    $('#editor').focus();
    if (savedRange) {
      const sel = window.getSelection();
      sel.removeAllRanges(); sel.addRange(savedRange);
    }
    document.execCommand('fontSize', false, e.target.value);
    e.target.value = '';
  });
  $('#btnInsertImage').onclick = () => $('#imageInput').click();
  $('#imageInput').onchange = e => {
    const f = e.target.files[0];
    if (f) insertImage(f);
    e.target.value = '';
  };

  // 总结
  $$('.range-chip').forEach(c => c.onclick = () => setRange(Number(c.dataset.days)));
  $('#btnRunSummary').onclick = runSummary;
  $('#btnSaveAsNote').onclick = async () => {
    if (!state.activeSummary) return;
    const v = $('#sumTargetDir').value;
    try {
      const n = await api(`/api/summaries/${state.activeSummary.id}/save-as-note`, {
        method: 'POST', body: { directory_id: v === '' ? null : Number(v) }
      });
      toast(`已生成笔记《${n.title}》`);
      await refresh();
    } catch (e) { toast('生成失败：' + e.message, 'err'); }
  };
  $('#btnExportWord').onclick = () => {
    if (state.activeSummary) {
      window.location.href = '/api/summaries/' + state.activeSummary.id + '/export';
      toast('正在导出 Word…');
    }
  };

  // 设置
  $('#btnSaveSettings').onclick = saveSettings;
  $('#btnTestConn').onclick = testConnection;
  $('#setProvider').onchange = applyProviderHints;
  $('#btnClearKey').onclick = () => {
    state.clearKey = true;
    $('#setApiKey').value = '';
    $('#testResult').textContent = '已标记清除，点「保存设置」后生效';
  };
  $('#setApiKey').oninput = () => { if ($('#setApiKey').value.trim()) state.clearKey = false; };
  $('#btnToggleKey').onclick = () => {
    const el = $('#setApiKey');
    const show = el.type === 'password';
    el.type = show ? 'text' : 'password';
    $('#btnToggleKey').textContent = show ? '隐藏' : '显示';
  };

  // 弹层通用
  $$('[data-close]').forEach(b => b.onclick = () => closeModal(b.dataset.close));
  $$('.modal').forEach(m => m.onclick = e => { if (e.target === m) m.classList.add('hidden'); });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') $$('.modal').forEach(m => m.classList.add('hidden'));
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's' && !$('#editorModal').classList.contains('hidden')) {
      e.preventDefault(); saveNote();
    }
  });
}

/* ---------------- 启动 ---------------- */
(async function init() {
  bindEvents();
  try { await refresh(); }
  catch (e) { toast('后端连接失败：' + e.message, 'err'); }
})();
