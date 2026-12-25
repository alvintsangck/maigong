"use strict";

const $ = (sel) => document.querySelector(sel);
const REASONS = { initial: "開始", purchase: "買咗", use: "用咗", adjust: "調整" };
const NO_CATEGORY = "未分類";

let items = [];
let currentItem = null;
let loginEpoch = 0;

async function api(path, options = {}) {
  const epoch = loginEpoch;
  const res = await fetch(path, {
    // The browser must set FormData's Content-Type, which includes the boundary.
    headers: options.body instanceof FormData ? {} : { "Content-Type": "application/json" },
    ...options,
  });
  if (epoch !== loginEpoch) throw loggedOutError(); // late reply from before a logout
  if (res.status === 401 && path !== "/auth/login") {
    showLogin($("#app").hidden ? "" : "登入過期咗，請再登入。");
    throw loggedOutError();
  }
  if (!res.ok) {
    let detail = `出錯（${res.status}）`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {}
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  const body = res.status === 204 ? null : await res.json();
  if (epoch !== loginEpoch) throw loggedOutError();
  return body;
}

function loggedOutError() {
  const err = new Error("請先登入");
  err.loggedOut = true;
  return err;
}

function showLogin(note = "") {
  loginEpoch += 1;
  items = [];
  currentItem = null;
  scanProposals = [];
  document.querySelectorAll("dialog[open]").forEach((d) => d.close());
  document.querySelectorAll("dialog form").forEach((f) => f.reset());
  $("#history-title").textContent = "記錄";
  $("#history-list").replaceChildren();
  $("#scan-list").replaceChildren();
  $("#scan-file").value = "";
  forgetPhoto();
  showStatus("");
  render();
  $("#app").hidden = true;
  $("#header-actions").hidden = true;
  $("#login").hidden = false;
  $("#login-form").reset();
  $("#login-error").hidden = true;
  $("#login-note").textContent = note;
  $("#login-note").hidden = !note;
  $("#login-form").password.focus();
}

function showApp() {
  $("#login").hidden = true;
  $("#app").hidden = false;
  $("#header-actions").hidden = false;
}

$("#login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = ev.currentTarget;
  const err = $("#login-error");
  err.hidden = true;
  $("#login-submit").disabled = true;
  try {
    await api("/auth/login", {
      method: "POST",
      body: JSON.stringify({ password: form.password.value }),
    });
    form.reset();
    loginEpoch += 1;
    showApp();
    await load();
  } catch (e) {
    if (e.loggedOut) return;
    err.textContent = e.status ? e.message : "連唔到米缸，檢查吓網絡再試";
    err.hidden = false;
  } finally {
    $("#login-submit").disabled = false;
  }
});

$("#logout-btn").addEventListener("click", async () => {
  try {
    await api("/auth/logout", { method: "POST" });
    showLogin("已經登出。");
  } catch (e) {
    if (!e.loggedOut) showStatus("登出唔到，你仲係登入緊，連返網絡再試");
  }
});

function fmt(n) {
  return Number.isInteger(n) ? String(n) : String(Math.round(n * 100) / 100);
}

function showStatus(msg) {
  const el = $("#status");
  el.textContent = msg;
  el.hidden = !msg;
  if (msg) setTimeout(() => { if (el.textContent === msg) el.hidden = true; }, 4000);
}

function renderItem(item) {
  const li = $("#item-tpl").content.firstElementChild.cloneNode(true);
  li.dataset.id = item.id;
  li.classList.toggle("low", item.is_low);
  li.querySelector(".name").textContent = item.name;
  li.querySelector(".meta").textContent = item.is_low
    ? `得返 ${fmt(item.quantity)} ${item.unit}（提醒線 ${fmt(item.min_quantity)}），要補貨`
    : `${item.category || NO_CATEGORY} · 提醒線 ${fmt(item.min_quantity)}`;
  li.querySelector(".qty").textContent = `${fmt(item.quantity)} ${item.unit}`;
  const minus = li.querySelector(".minus");
  minus.disabled = item.quantity < 1;
  minus.addEventListener("click", () => adjust(item, -1, "use"));
  li.querySelector(".plus").addEventListener("click", () => adjust(item, 1, "purchase"));
  li.querySelector(".info").addEventListener("click", () => openHistory(item));
  return li;
}

function render() {
  const low = items.filter((i) => i.is_low);
  $("#low-section").hidden = low.length === 0;
  $("#low-list").replaceChildren(...low.map(renderItem));

  const groups = new Map();
  for (const item of items) {
    const key = item.category || NO_CATEGORY;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  const names = [...groups.keys()].sort((a, b) =>
    a === NO_CATEGORY ? 1 : b === NO_CATEGORY ? -1 : a.localeCompare(b, "zh-HK"));
  $("#groups").replaceChildren(...names.map((name) => {
    const section = document.createElement("section");
    const h2 = document.createElement("h2");
    h2.textContent = name;
    const ul = document.createElement("ul");
    ul.className = "items";
    ul.append(...groups.get(name).map(renderItem));
    section.append(h2, ul);
    return section;
  }));

  $("#empty").hidden = items.length > 0;
  $("#category-options").replaceChildren(...names.filter((n) => n !== NO_CATEGORY).map((n) => {
    const o = document.createElement("option");
    o.value = n;
    return o;
  }));
}

async function load() {
  try {
    items = await api("/items");
    showApp();
    render();
  } catch (e) {
    if (e.loggedOut) return;
    showApp();
    showStatus(navigator.onLine ? `載入唔到：${e.message}` : "冇網絡，連返先再試");
  }
}

async function adjust(item, delta, reason) {
  try {
    const updated = await api(`/items/${item.id}/adjust`, {
      method: "POST",
      body: JSON.stringify({ delta, reason }),
    });
    items = items.map((i) => (i.id === updated.id ? updated : i));
    render();
  } catch (e) {
    if (e.loggedOut) return;
    showStatus(e.status === 400 ? `${item.name}已經唔夠減喇` : `改唔到：${e.message}`);
  }
}

const addDialog = $("#add-dialog");
const addForm = $("#add-form");
$("#add-btn").addEventListener("click", () => {
  addForm.reset();
  $("#add-error").hidden = true;
  addDialog.showModal();
  addForm.name.focus();
});
addForm.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = new FormData(addForm);
  const payload = {
    name: f.get("name").trim(),
    category: f.get("category").trim() || null,
    unit: f.get("unit").trim() || "件",
    quantity: Number(f.get("quantity") || 0),
    min_quantity: Number(f.get("min_quantity") || 0),
  };
  try {
    await api("/items", { method: "POST", body: JSON.stringify(payload) });
    addDialog.close();
    await load();
    showStatus(`加咗「${payload.name}」`);
  } catch (e) {
    if (e.loggedOut) return;
    const err = $("#add-error");
    err.textContent = e.status === 409 ? `已經有「${payload.name}」喇` : `儲存唔到：${e.message}`;
    err.hidden = false;
  }
});

const historyDialog = $("#history-dialog");
async function openHistory(item) {
  currentItem = item;
  $("#history-title").textContent = `${item.name}（而家 ${fmt(item.quantity)} ${item.unit}）`;
  const list = $("#history-list");
  list.replaceChildren();
  historyDialog.showModal();
  try {
    const moves = await api(`/items/${item.id}/movements`);
    if (moves.length === 0) {
      const li = document.createElement("li");
      li.textContent = "未有記錄";
      list.append(li);
      return;
    }
    list.append(...moves.map((m) => {
      const li = document.createElement("li");
      const left = document.createElement("div");
      const when = new Date(m.created_at.endsWith("Z") ? m.created_at : m.created_at + "Z");
      left.textContent = REASONS[m.reason] || m.reason;
      const small = document.createElement("small");
      small.textContent = when.toLocaleString("zh-HK", { dateStyle: "medium", timeStyle: "short" })
        + (m.note ? ` · ${m.note}` : "");
      left.append(small);
      const d = document.createElement("span");
      d.className = `delta ${m.delta >= 0 ? "pos" : "neg"}`;
      d.textContent = `${m.delta >= 0 ? "+" : ""}${fmt(m.delta)} ${item.unit}`;
      li.append(left, d);
      return li;
    }));
  } catch (e) {
    if (e.loggedOut) return;
    const li = document.createElement("li");
    li.textContent = `載入唔到記錄：${e.message}`;
    list.append(li);
  }
}
$("#delete-btn").addEventListener("click", async () => {
  if (!currentItem || !confirm(`真係要刪除「${currentItem.name}」同佢所有記錄？`)) return;
  try {
    await api(`/items/${currentItem.id}`, { method: "DELETE" });
    historyDialog.close();
    showStatus(`刪咗「${currentItem.name}」`);
    await load();
  } catch (e) {
    if (e.loggedOut) return;
    showStatus(`刪唔到：${e.message}`);
  }
});

const scanDialog = $("#scan-dialog");
let scanProposals = [];

function scanStep(step) {
  $("#scan-pick").hidden = step !== "pick";
  $("#scan-crop").hidden = step !== "crop";
  $("#scan-busy").hidden = step !== "busy";
  $("#scan-review").hidden = step !== "review";
  $("#scan-close-row").hidden = step === "review";
  if (step !== "error") $("#scan-error").hidden = true;
}

$("#scan-btn").addEventListener("click", () => {
  $("#scan-file").value = "";
  scanStep("pick");
  scanDialog.showModal();
});
$("#scan-again").addEventListener("click", () => { $("#scan-file").value = ""; scanStep("pick"); });

const FULL_PHOTO = { left: 0, top: 0, right: 1, bottom: 1 };
const MIN_CROP = 0.05;
let scanPhoto = null; // decoded photo, or null when the browser can't decode it
let crop = { ...FULL_PHOTO }; // fractions of the photo

function drawPhoto(canvas, box, maxSide) {
  const x = box.left * scanPhoto.width;
  const y = box.top * scanPhoto.height;
  const w = (box.right - box.left) * scanPhoto.width;
  const h = (box.bottom - box.top) * scanPhoto.height;
  const scale = Math.min(1, maxSide / Math.max(w, h));
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  canvas.getContext("2d").drawImage(scanPhoto, x, y, w, h, 0, 0, canvas.width, canvas.height);
}

// Crop before shrinking: long receipts are only readable if the text keeps its pixels.
// Drawing on a canvas also turns HEIC into JPEG.
async function croppedPhoto(file) {
  if (!scanPhoto) return file; // send as is and let the server decide
  const canvas = document.createElement("canvas");
  drawPhoto(canvas, crop, 1600);
  const blob = await new Promise((ok) => canvas.toBlob(ok, "image/jpeg", 0.85));
  if (!blob) throw new Error("剪裁唔到張相，試吓揀過第二張。");
  return blob;
}

function forgetPhoto() {
  scanPhoto?.close();
  scanPhoto = null;
  $("#crop-photo").width = 0;
}

function setCrop(next) {
  crop = next;
  const style = $("#crop-box").style;
  style.left = `${crop.left * 100}%`;
  style.top = `${crop.top * 100}%`;
  style.width = `${(crop.right - crop.left) * 100}%`;
  style.height = `${(crop.bottom - crop.top) * 100}%`;
}

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

/** The box after moving one corner, or the whole box when corner is undefined. */
function movedCrop(from, corner, dx, dy) {
  const box = { ...from };
  if (!corner) {
    dx = clamp(dx, -from.left, 1 - from.right);
    dy = clamp(dy, -from.top, 1 - from.bottom);
    return { left: from.left + dx, top: from.top + dy, right: from.right + dx, bottom: from.bottom + dy };
  }
  if (corner.includes("w")) box.left = clamp(from.left + dx, 0, from.right - MIN_CROP);
  else box.right = clamp(from.right + dx, from.left + MIN_CROP, 1);
  if (corner.includes("n")) box.top = clamp(from.top + dy, 0, from.bottom - MIN_CROP);
  else box.bottom = clamp(from.bottom + dy, from.top + MIN_CROP, 1);
  return box;
}

$("#crop-box").addEventListener("pointerdown", (ev) => {
  if (!ev.isPrimary) return;
  const box = ev.currentTarget;
  const corner = ev.target.dataset.corner;
  const from = crop;
  const area = $("#crop-area").getBoundingClientRect();
  const move = (e) => {
    if (e.pointerId !== ev.pointerId) return;
    const dx = (e.clientX - ev.clientX) / area.width;
    const dy = (e.clientY - ev.clientY) / area.height;
    setCrop(movedCrop(from, corner, dx, dy));
  };
  const stop = (e) => {
    if (e.pointerId !== ev.pointerId) return;
    box.removeEventListener("pointermove", move);
    box.removeEventListener("pointerup", stop);
    box.removeEventListener("pointercancel", stop);
  };
  box.setPointerCapture(ev.pointerId);
  box.addEventListener("pointermove", move);
  box.addEventListener("pointerup", stop);
  box.addEventListener("pointercancel", stop);
});

$("#crop-box").addEventListener("keydown", (ev) => {
  const step = { ArrowLeft: [-0.02, 0], ArrowRight: [0.02, 0], ArrowUp: [0, -0.02], ArrowDown: [0, 0.02] }[ev.key];
  if (!step) return;
  ev.preventDefault();
  setCrop(movedCrop(crop, ev.target.dataset.corner, ...step));
});

$("#scan-file").addEventListener("change", async (ev) => {
  const file = ev.target.files[0];
  if (!file) return;
  forgetPhoto();
  const photo = await createImageBitmap(file).catch(() => null);
  if ($("#scan-file").files[0] !== file || !scanDialog.open) { photo?.close(); return; }
  scanPhoto = photo;
  if (!photo) { await readPhoto(); return; }
  drawPhoto($("#crop-photo"), FULL_PHOTO, 1600);
  setCrop({ ...FULL_PHOTO });
  scanStep("crop");
});
$("#crop-again").addEventListener("click", () => { $("#scan-file").value = ""; scanStep("pick"); });
$("#crop-done").addEventListener("click", readPhoto);

async function readPhoto() {
  const kind = document.querySelector('input[name="kind"]:checked').value;
  scanStep("busy");
  try {
    const image = await croppedPhoto($("#scan-file").files[0]);
    const form = new FormData();
    form.append("file", image, "photo.jpg");
    form.append("kind", kind);
    const body = await api("/receipts/scan", { method: "POST", body: form });
    scanProposals = body.proposals;
    if (scanProposals.length === 0) throw new Error("張相入面搵唔到貨品，試吓影清楚啲。");
    renderProposals();
    scanStep("review");
  } catch (e) {
    if (e.loggedOut) return;
    scanStep(scanPhoto ? "crop" : "pick");
    const err = $("#scan-error");
    err.textContent = e.message;
    err.hidden = false;
  }
}

function renderProposals() {
  const list = $("#scan-list");
  list.replaceChildren(...scanProposals.map((p, idx) => {
    const li = document.createElement("li");
    li.dataset.idx = idx;

    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = true;
    check.setAttribute("aria-label", `套用 ${p.name}`);

    const line = document.createElement("div");
    line.className = "line";
    line.textContent = p.name;

    const edit = document.createElement("div");
    edit.className = "edit";
    const verb = document.createElement("span");
    verb.textContent = p.mode === "add" ? "買咗" : "而家有";
    const qty = document.createElement("input");
    qty.type = "number"; qty.min = "0"; qty.step = "any"; qty.setAttribute("inputmode", "decimal");
    qty.value = fmt(p.quantity);
    const unit = document.createElement("span");
    unit.textContent = p.unit;
    const target = document.createElement("select");
    const asNew = new Option(`新增「${p.name}」`, "");
    target.add(asNew);
    for (const it of items) target.add(new Option(`→ ${it.name}`, String(it.id)));
    target.value = p.item_id == null ? "" : String(p.item_id);
    edit.append(verb, qty, unit, target);

    const result = document.createElement("div");
    result.className = "result";
    const src = document.createElement("div");
    src.className = "src";
    src.textContent = `相入面：${p.source_text}`;

    const warn = document.createElement("div");
    warn.className = "warn";
    warn.setAttribute("role", "status");
    warn.textContent = `⚠️「${p.name}」同「${p.item_name}」個名唔似，睇清楚係咪同一樣嘢。`;

    const refresh = () => {
      warn.hidden = !p.name_differs || target.value !== String(p.item_id);
      const it = items.find((i) => String(i.id) === target.value);
      const q = Number(qty.value || 0);
      unit.textContent = it ? it.unit : p.unit;
      const now = it ? it.quantity : 0;
      const after = p.mode === "add" ? now + q : q;
      result.textContent = it
        ? `${it.name}：${fmt(now)} → ${fmt(after)} ${it.unit}`
        : `新物品：${fmt(after)} ${p.unit}`;
      li.classList.toggle("off", !check.checked);
    };
    [check, qty, target].forEach((el) => el.addEventListener("input", refresh));
    refresh();

    li.append(check, line, warn, edit, result, src);
    li._read = () => {
      if (!check.checked) return null;
      const it = items.find((i) => String(i.id) === target.value);
      return {
        item_id: it ? it.id : null,
        name: it ? it.name : p.name,
        quantity: Number(qty.value || 0),
        unit: it ? it.unit : p.unit,
        mode: p.mode,
      };
    };
    return li;
  }));
}

$("#scan-review").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const changes = [...$("#scan-list").children].map((li) => li._read()).filter(Boolean);
  if (changes.length === 0) { scanDialog.close(); return; }
  $("#scan-apply").disabled = true;
  try {
    const out = await api("/receipts/apply", { method: "POST", body: JSON.stringify({ changes }) });
    scanDialog.close();
    await load();
    showStatus(`改咗 ${out.applied} 樣嘢`);
  } catch (e) {
    if (e.loggedOut) return;
    const err = $("#scan-error");
    err.textContent = `套用唔到：${e.message}`;
    err.hidden = false;
  } finally {
    $("#scan-apply").disabled = false;
  }
});

document.querySelectorAll("[data-close]").forEach((b) =>
  b.addEventListener("click", () => b.closest("dialog").close()));

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && $("#login").hidden) load();
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

load();
