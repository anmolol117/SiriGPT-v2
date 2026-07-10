// Streaming chat client. Talks to the Python bridge over ws://127.0.0.1:<port>.
const port = new URLSearchParams(location.search).get("port") || "52411";
const $ = (id) => document.getElementById(id);

const state = { model: null, models: [], cloudModels: [], cloudEnabled: false, threads: [], thread: null, streaming: false, ws: null, attachments: [], webSearch: false, deepAnalysis: false };

const transcript = $("transcript");
const input = $("input");
const sendBtn = $("send");
const statusEl = $("status");
const menu = $("modelMenu");
const welcomeHTML = $("welcomeTpl").innerHTML;

const setStatus = (t) => (statusEl.textContent = t);
let current = null; // assistant turn being streamed
let currentAudio = null;
let isSummarizing = false;

function stopVoice() {
  if (currentAudio) {
    currentAudio.pause();
    currentAudio = null;
  }
  isSummarizing = false;
  const btn = $("voiceBtn");
  if (btn) {
    btn.classList.remove("active");
    btn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a9 9 0 0 1 0 14"/></svg>';
  }
  setStatus("connected");
}

// --- connection ---
function connect() {
  const ws = new WebSocket(`ws://127.0.0.1:${port}`);
  state.ws = ws;
  ws.onopen = () => { setStatus("connected"); send({ type: "list_models" }); send({ type: "list_threads" }); };
  ws.onclose = () => { setStatus("reconnecting…"); setTimeout(connect, 1000); };
  ws.onmessage = (e) => handle(JSON.parse(e.data));
  if (!transcript.children.length) {
    transcript.innerHTML = welcomeHTML;
    $("app").classList.add("is-empty");
  }
}
const send = (o) => state.ws?.readyState === 1 && state.ws.send(JSON.stringify(o));

function handle(msg) {
  switch (msg.type) {
    case "models": {
      state.models = msg.models;
      state.cloudModels = msg.cloud_models || [];
      state.cloudEnabled = !!msg.cloud_enabled;
      renderModelMenu();
      updateCloudStatus(state.cloudEnabled);
      if (!msg.ollama_up) return setStatus("Ollama not running — start it, then reopen");
      const usable = [...state.models, ...(state.cloudEnabled ? state.cloudModels : [])];
      if ((!state.model || !usable.includes(state.model)) && state.models.length) setModel(state.models[0]);
      setStatus(state.models.length ? "connected" : "no local models — pull one below");
      break;
    }
    case "threads": state.threads = msg.threads; renderThreads(); break;
    case "thread": renderThread(msg.thread_id, msg.messages); break;
    case "thread_id": state.thread = msg.thread_id; break;
    case "token":
      current.classList.remove("thinking");
      current.rawText = (current.rawText || "") + msg.content;
      if (window.marked) current.innerHTML = marked.parse(current.rawText);
      else current.textContent = current.rawText;
      transcript.scrollTop = transcript.scrollHeight;
      break;
    case "confirm": showConfirm(msg.request); break;
    case "transcript":
      input.value = (input.value + " " + msg.text).trim();
      input.dispatchEvent(new Event("input"));
      setStatus("connected"); input.focus();
      break;
    case "step": {
      current.classList.remove("thinking");
      const s = document.createElement("div");
      s.className = "step";
      s.textContent = msg.label;
      insertBlock(s);
      break;
    }
    case "images": renderImages(msg.results); break;
    case "chart": { const img = document.createElement("img"); img.className = "chart"; img.src = msg.data; insertBlock(img); break; }
    case "audio":
      if (!isSummarizing) return;
      setStatus("connected");
      currentAudio = new Audio(msg.data);
      currentAudio.onended = stopVoice;
      currentAudio.play().catch((e) => {
        setStatus("audio blocked: " + e.message);
        stopVoice();
      });
      break;
    case "settings":
      $("sysPrompt").value = msg.system_prompt || "";
      $("piText").value = msg.personal_intelligence || "";
      updateCloudStatus(msg.cloud_enabled);
      break;
    case "settings_saved":
      if (lastSaveBtn) {
        const btn = lastSaveBtn;
        const originalText = btn.textContent;
        btn.textContent = "✓ Saved";
        btn.classList.add("saved");
        setTimeout(() => {
          btn.textContent = originalText;
          btn.classList.remove("saved");
          if (lastSaveBtn === btn) lastSaveBtn = null;
        }, 2000);
      }
      break;
    case "done": endStream(); send({ type: "list_threads" }); break;
    case "pull_progress":
      setStatus(msg.total ? `${msg.status} ${Math.round(100 * msg.completed / msg.total)}%` : msg.status);
      break;
    case "error":
      current ? (current.textContent += `\n[error: ${msg.message}]`) : setStatus(`error: ${msg.message}`);
      endStream();
      break;
  }
}

// --- chat ---
function addTurn(role, text = "") {
  const w = $("welcome");
  if (w) { w.remove(); $("app").classList.remove("is-empty"); }
  const el = document.createElement("div");
  el.className = `turn ${role}`;
  el.rawText = text;
  if (role === "assistant" && text && window.marked) {
    el.innerHTML = marked.parse(text);
  } else {
    el.textContent = text;
  }
  transcript.appendChild(el);
  transcript.scrollTop = transcript.scrollHeight;
  return el;
}

function submit() {
  const text = input.value.trim();
  if (!text || state.streaming || !state.model) return;
  toggleMenu(false);
  togglePlus(false);
  const userTurn = addTurn("user", text);
  
  if (state.attachments.length) {
    const attachContainer = document.createElement("div");
    attachContainer.className = "attach-row";
    attachContainer.style.margin = "0 0 6px 0";
    state.attachments.forEach(p => {
      const chip = document.createElement("div");
      chip.className = "chip";
      chip.innerHTML = `<span>${p.split("/").pop()}</span>`;
      attachContainer.appendChild(chip);
    });
    userTurn.insertBefore(attachContainer, userTurn.firstChild);
  }

  input.value = ""; input.style.height = "auto";
  current = addTurn("assistant");
  current.classList.add("thinking");

  const row = document.createElement("div");
  row.className = "assistant-row";

  const workingOrbWrapper = document.createElement("div");
  workingOrbWrapper.className = "small-orb-wrapper working";
  workingOrbWrapper.id = "activeOrb";
  const workingOrbImg = document.createElement("img");
  workingOrbImg.src = "siri_orb.gif";
  workingOrbImg.className = "small-orb";
  workingOrbWrapper.appendChild(workingOrbImg);
  
  current.parentNode.insertBefore(row, current);
  row.appendChild(workingOrbWrapper);
  row.appendChild(current);

  state.streaming = true;
  sendBtn.classList.add("streaming"); sendBtn.disabled = true;
  send({ type: "chat", model: state.model, content: text, thread_id: state.thread,
         attachments: state.attachments, web_search: state.webSearch, deep_analysis: state.deepAnalysis });
  state.attachments = []; renderAttachments();
}

// --- request modes (per-turn toggles in the + menu) ---
function toggleMode(name) {
  state[name] = !state[name];
  renderModes();
}
function renderModes() {
  $("miWeb").setAttribute("aria-checked", String(state.webSearch));
  $("miDeep").setAttribute("aria-checked", String(state.deepAnalysis));
  const row = $("modeRow");
  const active = [["webSearch", "Web Search"], ["deepAnalysis", "Deep Analysis"]].filter(([k]) => state[k]);
  row.hidden = !active.length;
  row.innerHTML = "";
  for (const [key, label] of active) {
    const pill = document.createElement("div");
    pill.className = "mode-pill";
    pill.innerHTML = `<span>${label}</span>`;
    const x = document.createElement("button");
    x.textContent = "×"; x.type = "button";
    x.onclick = () => toggleMode(key);
    pill.appendChild(x);
    row.appendChild(pill);
  }
}

// --- attachments (native file picker via pywebview) ---
async function pickFiles() {
  if (!window.pywebview?.api?.pick_files) return setStatus("attachments only work in the app window");
  for (const p of (await window.pywebview.api.pick_files()) || [])
    if (!state.attachments.includes(p)) state.attachments.push(p);
  renderAttachments();
}
function renderAttachments() {
  const row = $("attachRow");
  row.innerHTML = "";
  row.hidden = !state.attachments.length;
  state.attachments.forEach((p, i) => {
    const chip = document.createElement("div");
    chip.className = "chip";
    chip.innerHTML = `<span>${p.split("/").pop()}</span>`;
    const x = document.createElement("button");
    x.textContent = "×"; x.type = "button";
    x.onclick = () => { state.attachments.splice(i, 1); renderAttachments(); };
    chip.appendChild(x);
    row.appendChild(chip);
  });
}

// --- mic dictation (MediaRecorder → backend faster-whisper) ---
let recorder;
async function toggleMic() {
  const btn = $("micBtn");
  if (recorder?.state === "recording") return recorder.stop();
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    recorder = new MediaRecorder(stream);
    const chunks = [];
    recorder.ondataavailable = (e) => chunks.push(e.data);
    recorder.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      btn.classList.remove("recording");
      const reader = new FileReader();
      reader.onload = () => { send({ type: "transcribe", audio: reader.result.split(",")[1], ext: "webm" }); setStatus("transcribing…"); };
      reader.readAsDataURL(new Blob(chunks, { type: "audio/webm" }));
    };
    recorder.start();
    btn.classList.add("recording");
    setStatus("recording… tap mic to stop");
  } catch (e) { setStatus("mic unavailable: " + e.message); }
}

// insert a result block above the streaming answer (or append if not streaming)
function insertBlock(el) {
  let target = current;
  if (current?.parentNode?.classList.contains("assistant-row")) {
    target = current.parentNode;
  }
  if (target?.parentNode) target.parentNode.insertBefore(el, target);
  else { 
    const w = $("welcome");
    if (w) { w.remove(); $("app").classList.remove("is-empty"); }
    transcript.appendChild(el); 
  }
  transcript.scrollTop = transcript.scrollHeight;
}

function renderImages(results) {
  const block = document.createElement("div");
  block.className = "result-block";
  const gallery = document.createElement("div");
  gallery.className = "gallery";
  for (const r of (results || []).slice(0, 8)) {
    const a = document.createElement("a");
    a.href = r.source || r.url; a.target = "_blank"; a.rel = "noopener";
    a.className = "result-img"; a.title = r.title || r.source || "";
    const img = document.createElement("img");
    img.src = r.thumb || r.url; img.loading = "lazy"; img.alt = r.title || "";
    a.appendChild(img); gallery.appendChild(a);
  }
  const note = document.createElement("div");
  note.className = "gallery-note";
  note.textContent = "Images via DuckDuckGo — tap any image for its source.";
  block.append(gallery, note);
  insertBlock(block);
}

function endStream() {
  const orb = $("activeOrb");
  if (orb) {
    orb.classList.remove("working");
    orb.removeAttribute("id");
  }
  state.streaming = false;
  current?.classList.remove("thinking");
  current = null;
  sendBtn.classList.remove("streaming"); sendBtn.disabled = false;
}

// --- threads ---
function newChat() {
  state.thread = null;
  confirmModal.hidden = true; // drop any stale confirmation from the previous chat
  transcript.innerHTML = welcomeHTML;
  $("app").classList.add("is-empty");
  renderThreads();
  input.focus();
}

function renderThread(tid, messages) {
  state.thread = tid;
  transcript.innerHTML = "";
  for (const m of messages) {
    if (m.type === "images") {
      renderImages(m.results);
    } else if (m.type === "chart") {
      const img = document.createElement("img");
      img.className = "chart";
      img.src = m.data;
      insertBlock(img);
    } else {
      addTurn(m.role, m.content);
    }
  }
  if (!messages.length) {
    transcript.innerHTML = welcomeHTML;
    $("app").classList.add("is-empty");
  } else {
    $("app").classList.remove("is-empty");
  }
  renderThreads();
}

function renderThreads() {
  const q = $("searchChats").value.toLowerCase();
  const list = $("threadList");
  list.innerHTML = "";
  for (const t of state.threads) {
    if (q && !t.title.toLowerCase().includes(q)) continue;
    const li = document.createElement("li");
    li.textContent = t.title || "New chat";
    if (t.thread_id === state.thread) li.classList.add("active");
    li.onclick = () => send({ type: "load_thread", thread_id: t.thread_id });
    li.ondblclick = (e) => {
      e.preventDefault();
      if (confirm(`Delete chat "${t.title || 'New chat'}"?`)) {
        send({ type: "delete_thread", thread_id: t.thread_id });
        if (state.thread === t.thread_id) newChat();
      }
    };
    list.appendChild(li);
  }
}

const clearAllChatsBtn = $("clearAllChatsBtn");
if (clearAllChatsBtn) {
  clearAllChatsBtn.addEventListener("click", () => {
    if (confirm("Are you sure you want to delete ALL chats? This cannot be undone.")) {
      send({ type: "clear_all_threads" });
      newChat();
    }
  });
}

// --- confirmation modal (destructive Siri actions) ---
const confirmModal = $("confirmModal");
function showConfirm(req) {
  $("confirmAction").textContent = req.action || "Confirm action";
  $("confirmDetail").textContent = req.detail || "";
  confirmModal.hidden = false;
}
function answerConfirm(approved) {
  confirmModal.hidden = true;
  if (!state.thread) return; // stale modal with no active run — nothing to resume
  current?.classList.add("thinking"); // back to streaming until the run finishes
  send({ type: "resume", model: state.model, thread_id: state.thread, approved });
}
$("confirmOk").addEventListener("click", () => answerConfirm(true));
$("confirmCancel").addEventListener("click", () => answerConfirm(false));

// --- model menu ---
function setModel(name) { state.model = name; $("modelName").textContent = name; renderModelMenu(); }
function renderModelMenu() {
  const list = $("modelList");
  list.innerHTML = "";
  for (const m of state.models) {
    const li = document.createElement("li");
    li.textContent = m;
    if (m === state.model) li.classList.add("active");
    li.onclick = () => { setModel(m); toggleMenu(false); };
    list.appendChild(li);
  }
  const cloud = $("cloudList");
  cloud.innerHTML = "";
  
  const defaultModels = [
    "gpt-oss:20b-cloud",
    "gpt-oss:120b-cloud",
    "gemma4:31b-cloud",
    "deepseek-v4-pro-cloud"
  ];
  
  const showMore = state.cloudExpanded || false;
  let modelsToShow = state.cloudModels.filter(m => defaultModels.includes(m));
  modelsToShow.sort((a, b) => defaultModels.indexOf(a) - defaultModels.indexOf(b));
  
  if (showMore) {
    const others = state.cloudModels.filter(m => !defaultModels.includes(m));
    modelsToShow = modelsToShow.concat(others);
  }

  for (const m of modelsToShow) {
    const li = document.createElement("li");
    li.className = state.cloudEnabled ? "" : "locked";
    if (m === state.model) li.classList.add("active");
    li.innerHTML = `<span>${m}</span><span class="cloud-badge" aria-hidden="true">☁</span>`;
    li.onclick = state.cloudEnabled ? () => { setModel(m); toggleMenu(false); } : () => $("apiKeyInput").focus();
    cloud.appendChild(li);
  }

  if (!showMore && state.cloudModels.length > defaultModels.length) {
    const li = document.createElement("li");
    li.innerHTML = `<span>Show more...</span>`;
    li.style.justifyContent = "center";
    li.style.color = "var(--ink-2)";
    li.onclick = () => {
      state.cloudExpanded = true;
      renderModelMenu();
    };
    cloud.appendChild(li);
  }

  $("cloudAuth").classList.toggle("enabled", state.cloudEnabled);
  $("apiKeyBtn").textContent = state.cloudEnabled ? "Remove key" : "Enable";
}
function toggleMenu(open) {
  const show = open ?? menu.hidden;
  if (show) {
    const rect = $("modelBtn").getBoundingClientRect();
    menu.style.bottom = `${window.innerHeight - rect.top + 8}px`;
    if (window.innerWidth > 720) {
      menu.style.left = `${rect.left}px`;
      menu.style.transform = `none`;
    } else {
      menu.style.left = "";
      menu.style.transform = "";
    }
  }
  menu.hidden = !show;
  $("modelBtn").setAttribute("aria-expanded", String(show));
}

// --- wiring ---
$("composer").addEventListener("submit", (e) => { e.preventDefault(); submit(); });
input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } });
input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 160) + "px"; });
$("newChat").addEventListener("click", newChat);
$("micBtn").addEventListener("click", toggleMic);
$("voiceBtn").addEventListener("click", () => {
  if (isSummarizing || currentAudio) return stopVoice();
  const turns = document.querySelectorAll(".turn.assistant");
  const last = turns[turns.length - 1]?.textContent.trim();
  if (!last) return setStatus("no answer to summarize yet");
  
  isSummarizing = true;
  const btn = $("voiceBtn");
  btn.classList.add("active");
  btn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="1.5" ry="1.5"/></svg>';
  
  setStatus("summarizing for voice…");
  send({ type: "voice_summary", model: state.model, text: last });
});

const plusMenu = $("plusMenu");
function togglePlus(open) {
  const show = open ?? plusMenu.hidden;
  if (show) {
    const rect = $("plusBtn").getBoundingClientRect();
    plusMenu.style.bottom = `${window.innerHeight - rect.top + 8}px`;
    if (window.innerWidth > 720) {
      plusMenu.style.left = `${rect.left}px`;
      plusMenu.style.transform = `none`;
    } else {
      plusMenu.style.left = "";
      plusMenu.style.transform = "";
    }
  }
  plusMenu.hidden = !show;
  $("plusBtn").setAttribute("aria-expanded", String(show));
}
$("plusBtn").addEventListener("click", () => togglePlus());
$("miAttach").addEventListener("click", () => { togglePlus(false); pickFiles(); });
$("miWeb").addEventListener("click", () => toggleMode("webSearch"));
$("miDeep").addEventListener("click", () => toggleMode("deepAnalysis"));
$("searchChats").addEventListener("input", renderThreads);
$("modelBtn").addEventListener("click", () => toggleMenu());
document.addEventListener("click", (e) => {
  if (!menu.hidden && !menu.contains(e.target) && !$("modelBtn").contains(e.target)) toggleMenu(false);
  if (!plusMenu.hidden && !plusMenu.contains(e.target) && !$("plusBtn").contains(e.target)) togglePlus(false);
});
$("pullBtn").addEventListener("click", () => {
  const m = $("pullInput").value.trim();
  if (m) { send({ type: "pull", model: m }); $("pullInput").value = ""; setStatus(`pulling ${m}…`); }
});
$("apiKeyBtn").addEventListener("click", () => {
  if (state.cloudEnabled) { send({ type: "set_api_key", key: "" }); setStatus("cloud disabled"); return; }
  const k = $("apiKeyInput").value.trim();
  if (k) { send({ type: "set_api_key", key: k }); $("apiKeyInput").value = ""; setStatus("Ollama Cloud enabled"); }
});

// --- settings panel ---
function updateCloudStatus(enabled) {
  const el = $("cloudStatus");
  if (el) el.textContent = enabled ? "Cloud enabled — a key is stored in your Keychain." : "Cloud not enabled.";
}
function showPane(name) {
  document.querySelectorAll(".nav-item").forEach((n) => n.classList.toggle("active", n.dataset.pane === name));
  document.querySelectorAll(".pane").forEach((p) => (p.hidden = p.dataset.pane !== name));
  if (name === "themes") renderPresets();
}
function openSettings() { $("settings").hidden = false; send({ type: "get_settings" }); showPane("prompt"); }
let lastSaveBtn = null;
function saveSettings(e) {
  lastSaveBtn = e ? e.currentTarget : null;
  send({ type: "save_settings", system_prompt: $("sysPrompt").value, personal_intelligence: $("piText").value });
}
function renderPresets() {
  const row = $("presetRow");
  const saved = JSON.parse(localStorage.getItem("theme") || "null");
  row.innerHTML = "";
  for (const id of Object.keys(Themes.PRESETS)) {
    const p = Themes.PRESETS[id];
    const b = document.createElement("button");
    b.type = "button";
    b.className = "preset" + (saved && saved.preset === id ? " active" : "");
    const siriVal = p ? p["--siri"] : "var(--siri)";
    const solidColor = siriVal.includes("gradient") ? (siriVal.match(/#[a-f0-9]{3,6}/i) || [])[0] || "#5b6cff" : siriVal;
    b.innerHTML =
      `<span class="swatch" style="background:${p ? p["--bg"] : "var(--bg)"}"></span>` +
      `<span class="swatch" style="background:${solidColor};clip-path:inset(62% 0 0 0)"></span>` +
      `<span class="label" style="color:${p ? p["--ink"] : "var(--ink)"}">${id}</span>`;
    b.onclick = () => { Themes.apply(id); renderPresets(); };
    row.appendChild(b);
  }
}

$("settingsBtn").addEventListener("click", openSettings);
$("settingsClose").addEventListener("click", () => ($("settings").hidden = true));
document.querySelectorAll(".nav-item").forEach((n) => n.addEventListener("click", () => showPane(n.dataset.pane)));
document.querySelectorAll("[data-save]").forEach((b) => b.addEventListener("click", saveSettings));
$("settingsCloudSave").addEventListener("click", () => {
  const k = $("settingsApiKey").value.trim();
  if (k) { send({ type: "set_api_key", key: k }); $("settingsApiKey").value = ""; }
});
$("settingsCloudClear").addEventListener("click", () => send({ type: "set_api_key", key: "" }));
$("themeImage").addEventListener("change", (e) => {
  const f = e.target.files[0];
  if (!f) return;
  const r = new FileReader();
  r.onload = () => { Themes.applyImage(r.result); renderPresets(); };
  r.readAsDataURL(f);
});
$("themeReset").addEventListener("click", () => { Themes.reset(); renderPresets(); });

Themes.init();
connect();
