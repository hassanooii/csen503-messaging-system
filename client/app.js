/* Hassan: phone chat page.
 * Layout of this file:
 *   1. state            4. incoming messages (dedupe + ack)
 *   2. transports       5. sending (encrypt, outbox)
 *   3. auth + history   6. UI rendering + events
 * The two transports (WebSocket / HTTP polling) share one tiny interface:
 *   start(), send(obj) -> Promise<bool>, close()
 * so the protocol switch only swaps which class is used. */
"use strict";
const $ = id => document.getElementById(id);
const sleep = ms => new Promise(r => setTimeout(r, ms));
let lastMessageIdTime = 0;
function uid() {
  // SQLite uses the ID to break timestamp ties when replaying a backlog.
  lastMessageIdTime = Math.max(Date.now(), lastMessageIdTime + 1);
  const random = Array.from(crypto.getRandomValues(new Uint8Array(16)),
    byte => byte.toString(16).padStart(2, "0")).join("");
  return lastMessageIdTime.toString(16).padStart(12, "0") + "-" + random;
}
// Protocol B addresses live in ONE place, so changing them later is a one-place edit.
const HTTP_API = {
  send: "/http/send",
  ack: user => `/http/ack/${encodeURIComponent(user)}`,
  poll: user => `/http/poll/${encodeURIComponent(user)}`,
};

/* ---------- 1. state ---------- */
let me = null, peer = null, transport = null;
const chats = Object.create(null);  // peer name -> array of messages
const unread = Object.create(null); // peer name -> count
const seen = new Set();    // message ids already shown (no duplicates on screen)
class SendRejected extends Error {}
const outbox = [];         // messages waiting for a connection (no loss on our side)
let knownUsers = [];
const keyStorageName = other => "chat-key:" + JSON.stringify([me, other]);
const keyDialog = $("key-dialog");
let keyPeer = null;

async function conversationKey(other) {
  const value = localStorage.getItem(keyStorageName(other));
  if (!value) throw new Error("Set a shared chat key first.");
  return E2E.importSharedKey(value);
}

function setChatKey() {
  const other = peer;
  if (!other) return;
  keyPeer = other;
  $("key-title").textContent = "Chat key for " + other;
  $("key-value").value = localStorage.getItem(keyStorageName(other)) || "";
  $("key-status").textContent = "";
  keyDialog.showModal();
}

async function copyChatKey() {
  const input = $("key-value");
  if (!input.value.trim()) {
    $("key-status").textContent = "Generate a key or paste one first.";
    return;
  }
  try {
    await navigator.clipboard.writeText(input.value.trim());
    $("key-status").textContent = "Copied. Share the key privately.";
  } catch {
    input.focus();
    input.select();
    $("key-status").textContent = "Copy the selected key.";
  }
}

async function saveChatKey() {
  const other = keyPeer;
  if (!other) return;
  const value = $("key-value").value.trim();
  try {
    await E2E.importSharedKey(value);
    const name = keyStorageName(other);
    const current = localStorage.getItem(name);
    if (current && current !== value &&
        !window.confirm("Replacing the key can lock older messages. Replace it?")) return;
    localStorage.setItem(name, value);
    keyDialog.close();
    for (const item of chats[other] || []) {
      if (item.locked) seen.delete(item.id);
    }
    chats[other] = (chats[other] || []).filter(item => !item.locked);
    await loadHistory();
    if (peer === other) { toast("Chat with " + other); renderLog(); }
  } catch (error) {
    $("key-status").textContent = error.message;
  }
}

$("key-generate").onclick = () => {
  $("key-value").value = E2E.generateSharedKey();
  $("key-status").textContent = "Copy the key, then save it for this chat.";
};
$("key-copy").onclick = copyChatKey;
$("key-cancel").onclick = () => keyDialog.close();
$("key-save").onclick = saveChatKey;
keyDialog.addEventListener("close", () => { $("key-value").value = ""; keyPeer = null; });

/* ---------- 2. transports ---------- */
class WsTransport {                       // Protocol A
  pendingSends = new Map();

  start() { this.stopped = false; this.retry = 500; this.open(); }
  open() {
    if (this.stopped) return;
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const socket = this.ws = new WebSocket(`${scheme}://${location.host}/ws/${encodeURIComponent(me)}`);
    socket.onopen = () => {
      if (this.stopped || this.ws !== socket) return;
      this.retry = 500; setStatus(true); loadHistory(); flushOutbox();
    };
    socket.onmessage = event => {
      if (this.stopped || this.ws !== socket) return;
      let message;
      try { message = JSON.parse(event.data); } catch { return; }
      const complete = this.pendingSends.get(message.id);
      if (complete && (message.type === "ack" || message.type === "error")) {
        complete(message);
      } else {
        handleIncoming(message);
      }
    };
    socket.onclose = () => {
      if (this.stopped || this.ws !== socket) return;
      this.clearPendingSends();
      setStatus(false);
      this.reconnectTimer = setTimeout(() => this.open(), this.retry = Math.min(this.retry * 2, 4000));
    };
    socket.onerror = () => socket.close();
  }
  async send(obj) {
    if (this.stopped || this.ws?.readyState !== WebSocket.OPEN) return false;
    if (obj.type === "ack") {
      this.ws.send(JSON.stringify(obj));
      return true;
    }
    return new Promise((resolve, reject) => {
      const finish = message => {
        clearTimeout(timeout);
        this.pendingSends.delete(obj.id);
        if (message?.type === "error" && message.code !== "server_error") {
          reject(new SendRejected(message.detail));
        } else {
          resolve(message?.type === "ack");
        }
      };
      const timeout = setTimeout(finish, 5000);
      this.pendingSends.set(obj.id, finish);
      try { this.ws.send(JSON.stringify(obj)); } catch { finish(); }
    });
  }
  reconnectNow() {
    if (this.stopped || this.ws?.readyState === WebSocket.CONNECTING) return;
    this.closeSocket();
    setStatus(false);
    this.open();
  }
  clearPendingSends() {
    for (const finish of this.pendingSends.values()) finish();
  }
  closeSocket() {
    clearTimeout(this.reconnectTimer);
    this.clearPendingSends();
    const socket = this.ws;
    this.ws = null;
    socket?.close();
  }
  close() { this.stopped = true; this.closeSocket(); }
}

class HttpTransport {                     // Protocol B: POST to send, poll every second
  start() { this.stopped = false; this.loop(); }
  async loop() {
    while (!this.stopped) {
      this.pollAbort = new AbortController();
      const poll = this.pollAbort;
      const timeout = setTimeout(() => poll.abort(), 3000);
      try {
        const r = await fetch(HTTP_API.poll(me), { signal: poll.signal });
        if (!r.ok) throw new Error(r.status);
        const data = await r.json();
        if (this.stopped) return;
        setStatus(true);
        for (const m of data.messages) handleIncoming(m);
        flushOutbox();
      } catch (e) {
        if (!this.stopped) setStatus(false);
      } finally {
        clearTimeout(timeout);
      }
      await sleep(1000);
    }
  }
  async send(obj) {
    let response;
    try {
      response = await fetch(obj.type === "ack" ? HTTP_API.ack(me) : HTTP_API.send, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(obj), signal: AbortSignal.timeout(3000) });
    } catch (e) { return false; }
    if (obj.type === "chat" && [400, 422].includes(response.status)) {
      const error = await response.json();
      throw new SendRejected(typeof error.detail === "string" ? error.detail : "Server rejected a message");
    }
    return response.ok;
  }
  reconnectNow() {}
  close() { this.stopped = true; this.pollAbort?.abort(); }
}

function useProtocol(name) {
  if (transport) transport.close();
  transport = name === "http" ? new HttpTransport() : new WsTransport();
  transport.start();
}

/* ---------- 3. auth + history ---------- */
async function authCall(path) {
  if (!globalThis.crypto?.subtle) return;
  const body = { username: $("u").value.trim(), password: $("p").value };
  if (!body.username || !body.password) return ($("auth-msg").textContent = "Enter a username and a password.");
  try {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json();
    if (!r.ok || d.ok === false) return ($("auth-msg").textContent = d.error || "Request failed.");
    if (path.endsWith("register")) return ($("auth-msg").textContent = "Account created. Now log in.");
    $("p").value = "";
    await startSession(body.username);
  } catch (e) { $("auth-msg").textContent = "Cannot reach the server. Check the Wi-Fi and the address."; }
}

async function startSession(name) {
  me = name;
  $("auth").hidden = true; $("app").hidden = false;
  await loadHistory();                                 // full history from the server
  await restoreOutbox();
  useProtocol($("proto").value);
  const lastPeer = localStorage.getItem("chat-peer-" + me);   // reopen the chat that was open before the refresh
  if (lastPeer && lastPeer !== me) { if (!knownUsers.includes(lastPeer)) knownUsers.push(lastPeer); openChat(lastPeer); }
  refreshUsers(); setInterval(refreshUsers, 5000);
}

async function loadHistory() {
  try {
    const response = await fetch(`/api/history/${encodeURIComponent(me)}`);
    if (!response.ok) return;
    const list = await response.json();
    for (const m of list) await addIncoming(m, false);
  } catch (e) { console.warn("history unavailable", e); }
}

async function refreshUsers() {
  try { knownUsers = (await (await fetch("/api/users")).json()).filter(u => u !== me); renderUsers(); } catch (e) {}
}

/* ---------- 4. incoming messages ---------- */
async function handleIncoming(m) {
  if (m.type === "ack") return;                         // acks for our own sends: nothing to show
  if (m.type === "error") return toast(m.detail || m.error || "Server rejected a message");
  if (!m.id || !m.from) return;
  // Always ack, even if it is a duplicate, so the server stops resending it.
  if (m.to === me) transport?.send({ type: "ack", id: m.id }).catch(console.warn);
  await addIncoming(m, true);
}

async function addIncoming(m, live) {
  if (seen.has(m.id)) return;                           // already on screen -> ignore (no duplicates)
  seen.add(m.id);
  const mine = m.from === me, other = mine ? m.to : m.from;
  let text, locked = false;
  try {
    text = await E2E.decrypt(m.text, await conversationKey(other), m);
  } catch (error) {
    text = "[Set the shared chat key to read this message]";
    locked = true;
  }
  (chats[other] ||= []).push({ id: m.id, mine, text, time: m.time, locked });
  if (!knownUsers.includes(other) && other !== me) knownUsers.push(other);
  if (live && other !== peer) unread[other] = (unread[other] || 0) + 1;
  renderUsers(); if (other === peer) renderLog();
}

/* ---------- 5. sending ---------- */
let composeQueue = Promise.resolve();
function sendText() {
  const box = $("text"), text = box.value;
  if (!text.trim() || !peer) return;
  const other = peer;
  composeQueue = composeQueue.then(() => queueMessage(box, text, other)).catch(error => toast(error.message));
}

async function queueMessage(box, text, other) {
  const msg = { type: "chat", id: uid(), from: me, to: other,
                time: Math.floor(Date.now() / 1000) };
  try {
    msg.text = await E2E.encrypt(text, await conversationKey(other), msg);
  } catch (error) {
    toast(error.message);
    return;
  }
  if (box.value === text) { box.value = ""; autosize(); }
  seen.add(msg.id);
  const item = { id: msg.id, mine: true, text, time: msg.time, pending: true };
  (chats[other] ||= []).push(item); renderLog();
  queuedAt = Math.max(Date.now(), queuedAt + 1);
  outbox.push({ msg, item, queuedAt }); writeOutboxEntry(msg, false); flushOutbox();
}

const outboxPrefix = () => "chat-outbox:" + me + ":";
let queuedAt = 0;

function writeOutboxEntry(msg, failed) {
  try {
    const name = outboxPrefix() + msg.id;
    if (failed === undefined) localStorage.removeItem(name);
    else localStorage.setItem(name, JSON.stringify({
      msg, failed, queuedAt: outbox.find(entry => entry.msg.id === msg.id)?.queuedAt,
    }));
  } catch {
    toast("This browser could not save the outbox. Keep this tab open.");
  }
}

async function restoreOutbox() {
  const names = Object.keys(localStorage).filter(name => name.startsWith(outboxPrefix()));
  const saved = [];
  for (const name of names) {
    try {
      const entry = JSON.parse(localStorage.getItem(name));
      if (entry?.msg?.from === me) saved.push(entry);
    } catch { continue; }
  }
  saved.sort((a, b) => (a.queuedAt ?? a.msg.time * 1000) - (b.queuedAt ?? b.msg.time * 1000));
  for (const record of saved) {
    const {msg, failed} = record;
    if (seen.has(msg.id)) {
      writeOutboxEntry(msg);
      continue;
    }
    await addIncoming(msg, false);
    const item = chats[msg.to].find(entry => entry.id === msg.id);
    item.failed = failed;
    item.pending = !failed;
    const order = record.queuedAt ?? msg.time * 1000;
    queuedAt = Math.max(queuedAt, order);
    outbox.push({msg, item, queuedAt: order});
  }
}

let flushing = false;
let outboxRetry;
function hasReadyMessage() {
  const earlier = new Set();
  return outbox.some(({msg, item}) => {
    if (earlier.has(msg.to)) return false;
    earlier.add(msg.to);
    return !item.failed;
  });
}

async function flushOutbox() {
  if (flushing) return;
  flushing = true;
  clearTimeout(outboxRetry);
  try {
    const blocked = new Set();
    for (const entry of [...outbox]) {
      const {msg, item} = entry;
      if (!transport) break;
      if (blocked.has(msg.to)) continue;
      if (item.failed) { blocked.add(msg.to); continue; }
      try {
        if (!await transport.send(msg)) break;
        outbox.splice(outbox.indexOf(entry), 1);
        writeOutboxEntry(msg);
      } catch (error) {
        if (!(error instanceof SendRejected)) break;
        item.failed = true;
        blocked.add(msg.to);
        writeOutboxEntry(msg, true);
        toast(error.message);
      }
      item.pending = false;
      renderLog();
    }
  } finally {
    flushing = false;
    if (hasReadyMessage()) outboxRetry = setTimeout(flushOutbox, 1000);
  }
}

/* ---------- 6. UI ---------- */
function setStatus(on) {
  $("dot").className = "dot " + (on ? "on" : "off");
  $("status").textContent = on ? "Connected" : "Offline, reconnecting…";
}
function toast(t) { $("title").textContent = t; }

function renderUsers() {
  const names = [...new Set([...knownUsers, ...Object.keys(chats)])].sort();
  $("users").replaceChildren(...names.map(n => {
    const b = document.createElement("button");
    b.textContent = n; if (n === peer) b.className = "active";
    if (unread[n]) { const s = document.createElement("span"); s.className = "badge"; s.textContent = unread[n]; b.append(s); }
    b.onclick = () => openChat(n); return b;
  }));
}
function openChat(n) {
  peer = n; unread[n] = 0; $("title").textContent = "Chat with " + n;
  localStorage.setItem("chat-peer-" + me, n);
  $("chat-key").hidden = false;
  $("text").disabled = $("btn-send").disabled = false; renderUsers(); renderLog();
}
function renderLog() {
  const log = $("log");
  const messages = [...(chats[peer] || [])].sort((a, b) =>
    a.time - b.time || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  log.replaceChildren(...messages.map(m => {
    const d = document.createElement("div");
    d.className = "msg" + (m.mine ? " mine" : "") + (m.pending ? " pending" : "");
    d.textContent = m.text;                              // textContent => special characters shown exactly as typed
    const t = document.createElement("small");
    const delivery = m.pending ? " · queued" : m.failed ? " · failed" : m.mine ? " · sent" : "";
    t.textContent = new Date(m.time * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) + delivery;
    d.append(t);
    if (m.failed) {
      const retry = document.createElement("button");
      retry.textContent = "Retry";
      retry.onclick = () => {
        m.failed = false;
        m.pending = true;
        const entry = outbox.find(entry => entry.item === m);
        if (entry) writeOutboxEntry(entry.msg, false);
        renderLog();
        flushOutbox();
      };
      d.append(retry);
      const discard = document.createElement("button");
      discard.textContent = "Discard";
      discard.onclick = () => {
        const index = outbox.findIndex(entry => entry.item === m);
        if (index < 0 || !window.confirm("Discard this failed message?")) return;
        const [{msg}] = outbox.splice(index, 1);
        writeOutboxEntry(msg);
        chats[msg.to] = chats[msg.to].filter(item => item !== m);
        renderLog();
        flushOutbox();
      };
      d.append(discard);
    } return d;
  }));
  log.scrollTop = log.scrollHeight;
}
function autosize() { const t = $("text"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 96) + "px"; }

$("btn-login").onclick = () => authCall("/api/login");
$("btn-register").onclick = () => authCall("/api/register");
$("btn-send").onclick = sendText;
$("chat-key").onclick = setChatKey;
$("text").oninput = autosize;
$("text").onkeydown = e => {
  const phone = matchMedia("(pointer: coarse)").matches;      // new line
  if (e.key === "Enter" && !e.shiftKey && !phone) { e.preventDefault(); sendText(); }
};
$("proto").onchange = () => useProtocol($("proto").value);
$("btn-logout").onclick = async () => {
  try {
    const response = await fetch("/api/logout", { method: "POST" });
    if (!response.ok) throw new Error();
    localStorage.removeItem("chat-peer-" + me);
    location.reload();
  } catch (error) {
    toast("Could not log out. Check your connection and try again.");
  }
};
// When the phone's network returns, reconnect immediately instead of waiting for the backoff timer.
window.addEventListener("online", () => transport && transport.reconnectNow());
window.addEventListener("offline", () => {
  if (transport instanceof WsTransport) transport.closeSocket();
  if (transport) setStatus(false);
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && transport instanceof WsTransport &&
      (!transport.ws || transport.ws.readyState >= WebSocket.CLOSING)) transport.reconnectNow();
});
// Restore the session after a refresh (Log out clears it).
if (globalThis.crypto?.subtle) {
  fetch("/api/session")
    .then(response => response.ok ? response.json() : null)
    .then(session => { if (session) return startSession(session.username); })
    .catch(error => console.warn("Session unavailable", error));
} else {
  $("https-required").hidden = false;
  $("btn-login").disabled = true;
  $("btn-register").disabled = true;
}
