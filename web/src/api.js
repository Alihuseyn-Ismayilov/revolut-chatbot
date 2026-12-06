// Streams a RAG answer from the FastAPI backend (Server-Sent Events over fetch).
// Same-origin by default; set VITE_API_URL at build time when the API lives elsewhere (e.g. a Hugging Face Space).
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

export async function streamChat(message, history, onEvent, signal) {
  const post = () =>
    fetch(`${BASE}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Access-Code": getCode() },
      body: JSON.stringify({ message, history }),
      signal,
    });
  const res = await post();
  if (res.status === 401) {
    const e = new Error("Access code required");
    e.name = "AccessError";
    throw e;
  }
  if (res.status === 429) throw new Error("You're sending messages too fast - please wait a minute.");
  if (!res.ok || !res.body) throw new Error(`Server error (${res.status})`);

  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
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
}

export const getHealth = () => fetch(`${BASE}/api/health`).then((r) => r.json());
export const getSamples = () => fetch(`${BASE}/api/samples`).then((r) => r.json());
