"use strict";

const $ = (sel) => document.querySelector(sel);
const REASONS = { initial: "開始", purchase: "買咗", use: "用咗", adjust: "調整" };
const NO_CATEGORY = "未分類";

let items = [];
let currentItem = null;

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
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
  return res.status === 204 ? null : res.json();
}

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
    render();
  } catch (e) {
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
    showStatus(e.status === 400 ? `${item.name}已經唔夠減喇` : `改唔到：${e.message}`);
  }
}

// ---- add item ----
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
    const err = $("#add-error");
    err.textContent = e.status === 409 ? `已經有「${payload.name}」喇` : `儲存唔到：${e.message}`;
    err.hidden = false;
  }
});

// ---- history ----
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
    showStatus(`刪唔到：${e.message}`);
  }
});

document.querySelectorAll("[data-close]").forEach((b) =>
  b.addEventListener("click", () => b.closest("dialog").close()));

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") load();
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

load();
