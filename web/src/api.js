// Streams a RAG answer from the FastAPI backend (Server-Sent Events over fetch).
// Same-origin by default; set VITE_API_URL at build time when the API lives elsewhere (e.g. Render).
const BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

const getCode = () => {
  try {
    return localStorage.getItem("access-code") || "";
  } catch {
    return "";
  }
};

export const setAccessCode = (c) => {
  try {
    localStorage.setItem("access-code", c);
  } catch {
    /* ignore */
  }
};

// One id per open tab (not persisted): lets the server count open browsers and drop a tab the moment it closes.
export const SID = Math.random().toString(36).slice(2, 12) + Date.now().toString(36);

/** Error with a `kind` the UI turns into a specific message. */
const fail = (kind, message, extra = {}) => Object.assign(new Error(message), { kind, ...extra });

export async function streamChat(message, history, onEvent, signal) {
  let res;
  try {
    res = await fetch(`${BASE}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Access-Code": getCode() },
      body: JSON.stringify({ message, history, sid: SID }),
      signal,
    });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw fail("network", "Network error"); // server asleep, offline or blocked - the UI probes /api/ping to tell which
  }
  if (res.status === 401) throw fail("access", "Access code required", { name: "AccessError" });
  if (res.status === 429) throw fail("rate", "Too many requests");
  if (res.status === 503) {
    const d = (await res.json().catch(() => ({})))?.detail;
    if (d?.code === "busy") throw fail("busy", "Server busy", d);
    throw fail("waking", "Server starting"); // Render's proxy answers 502/503 while the free instance boots
  }
  if (res.status === 502 || res.status === 504) throw fail("waking", "Server starting");
  if (!res.ok || !res.body) throw fail("server", `Server error (${res.status})`);

  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const frame = buf.slice(0, i).trim();
        buf = buf.slice(i + 2);
        if (frame.startsWith("data:")) onEvent(JSON.parse(frame.slice(5).trim()));
      }
    }
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw fail("dropped", "Connection dropped"); // stream cut mid-answer (server restarted / timed out)
  }
}

/** Heartbeat + liveness probe. Rejects on timeout/offline. Returns {online, active, max_active, waiting}. */
export async function ping(timeoutMs = 4000) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const r = await fetch(`${BASE}/api/ping?sid=${SID}`, { signal: ctl.signal, cache: "no-store" });
    if (!r.ok) throw new Error(String(r.status));
    return await r.json();
  } finally {
    clearTimeout(t);
  }
}

/** Tell the server this tab is gone (works while the page is unloading). */
export function endSession() {
  try {
    navigator.sendBeacon?.(`${BASE}/api/session/end?sid=${SID}`);
  } catch {
    /* ignore */
  }
}

export const getHealth = () => fetch(`${BASE}/api/health`).then((r) => r.json());
export const getSamples = () => fetch(`${BASE}/api/samples`).then((r) => r.json());
