import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import { endSession, getHealth, getSamples, ping, setAccessCode, streamChat } from "./api.js";

const WAKE_SECS = 60; // typical cold start of the free Render instance
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Specific, human explanation for each way a request can fail.
async function explain(e) {
  switch (e.kind) {
    case "busy":
      return `Server busy: ${e.active} of ${e.max_active} answer slots are in use and ${e.online} people are online. This is a free server, so it can only write a few answers at once. Nothing is wrong with your question - please try again in a few seconds.`;
    case "rate":
      return "You're sending messages too fast (limit: 20 per minute). Please wait a minute and try again.";
    case "waking":
      return "The free server is still waking up (it sleeps after 15 minutes without visitors and needs about a minute to start). Please try again in a moment.";
    case "dropped":
      return "The connection dropped in the middle of the answer - the server probably timed out or restarted because it is overloaded. Please try again.";
    case "down":
      return "The backend didn't wake up in time. The free server may be out of capacity or down. Please try again in a few minutes.";
    case "network": {
      const alive = await ping(3000).then(() => true, () => false);
      return alive
        ? "Your request didn't get through (network hiccup or the server timed out). Please try again."
        : "Can't reach the backend: it is asleep, restarting or offline. It normally wakes up within a minute - try again shortly.";
    }
    default:
      return `The backend hit an error (${e.message || "unknown"}). Please try again.`;
  }
}

const STORE = "help-assistant-chats-v2";
const uid = () => Math.random().toString(36).slice(2, 10);
const EMOJI = ["❄️", "🏧", "⏳", "🪪", "💎", "⚖️", "🛡️", "₿", "🏷️", "🔁"];

function loadChats() {
  try {
    return JSON.parse(localStorage.getItem(STORE)) || [];
  } catch {
    return [];
  }
}

// Turn "[1]" / "[1][3]" into links the markdown renderer can style as citation chips.
const withCiteLinks = (t) => t.replace(/\[(\d{1,2})\]/g, "[$1](#cite-$1)");

/* ---------- small pieces ---------- */
const Orb = ({ size = 30, spin = false }) => (
  <span className={"orb" + (spin ? " spin" : "")} style={{ width: size, height: size }} aria-hidden="true">
    <i />
  </span>
);

const Svg = ({ d, size = 16, sw = 2, children }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={sw} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d ? <path d={d} /> : children}
  </svg>
);

// circular gauge for the retrieval confidence (bge cosine lives in ~0.5-0.9)
function Ring({ value }) {
  const p = Math.min(1, Math.max(0.04, (value - 0.5) / 0.4));
  const c = 2 * Math.PI * 8;
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
      <circle cx="11" cy="11" r="8" fill="none" stroke="rgba(255,255,255,.12)" strokeWidth="3" />
      <circle cx="11" cy="11" r="8" fill="none" stroke="url(#rg)" strokeWidth="3" strokeLinecap="round" strokeDasharray={`${c * p} ${c}`} transform="rotate(-90 11 11)" />
      <defs>
        <linearGradient id="rg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7c6cff" />
          <stop offset="1" stopColor="#22d3ee" />
        </linearGradient>
      </defs>
    </svg>
  );
}

function Badge({ msg }) {
  if (msg.streaming || !msg.mode) return null;
  const s = msg.ms != null ? (msg.ms / 1000).toFixed(msg.ms < 1000 ? 2 : 1) + "s" : "";
  const why = { quota: "AI quota reached", timeout: "AI timed out", overloaded: "AI overloaded", empty: "AI returned nothing", nokey: "no AI key" }[msg.warn];
  const map = {
    llm: msg.cached ? { cls: "zap", t: "Instant · from cache" } : { cls: "ai", t: `Gemini · ${s}` },
    extractive: { cls: "warn", t: `Retrieval only · ${why || "AI unavailable"}` },
    refusal: { cls: "shield", t: msg.cached ? "Out of scope · cached" : "Out of scope" },
    blocked: { cls: "shield", t: "Blocked by safety filter" },
  };
  const b = map[msg.mode] ?? map.llm;
  if (msg.cached && msg.mode === "refusal") b.cls = "zap";
  return (
    <span className={"badge " + b.cls}>
      {b.cls === "zap" ? <Svg d="M13 2 3 14h9l-1 8 10-12h-9l1-8z" size={12} /> : b.cls === "shield" ? <Svg d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" size={12} /> : <Svg d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z" size={12} />}
      {b.t}
    </span>
  );
}

function CopyBtn({ text }) {
  const [ok, setOk] = useState(false);
  return (
    <button
      className="ghost"
      aria-label="Copy answer"
      onClick={() => {
        navigator.clipboard?.writeText(text.replace(/\[\d{1,2}\]/g, "").trim()).then(() => {
          setOk(true);
          setTimeout(() => setOk(false), 1400);
        });
      }}
    >
      {ok ? <Svg d="M20 6 9 17l-5-5" size={14} /> : <Svg size={14}><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V6a2 2 0 0 1 2-2h9" /></Svg>}
      {ok ? "Copied" : "Copy"}
    </button>
  );
}

function Message({ msg, onCite, onOpen, active }) {
  if (msg.role === "user") {
    return (
      <div className="row user rise">
        <div className="bubble">{msg.content}</div>
      </div>
    );
  }
  const n = msg.sources?.length || 0;
  return (
    <div className="row bot rise">
      <Orb size={32} spin={msg.streaming} />
      <div className="body">
        <div className={"md" + (msg.streaming && msg.content ? " caret" : "")}>
          {msg.content ? (
            <ReactMarkdown
              components={{
                a: ({ href, children }) => {
                  const m = /^#cite-(\d+)$/.exec(href || "");
                  return m ? (
                    <button className="chip" onClick={() => onCite(Number(m[1]))} title="Show source">
                      {m[1]}
                    </button>
                  ) : (
                    <a href={href} target="_blank" rel="noreferrer">
                      {children}
                    </a>
                  );
                },
              }}
            >
              {withCiteLinks(msg.content)}
            </ReactMarkdown>
          ) : msg.error ? null : (
            <span className="typing">
              <i /> <i /> <i />
              <em className="stage">{msg.waiting ? "Waking the free server… your question will be sent automatically" : msg.sources ? "Gemini is writing the answer…" : msg.meta ? "Reading the best matches…" : "Searching the Help Centre…"}</em>
            </span>
          )}
        </div>
        {msg.notice && (
          <div className="notice">
            <Svg d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" size={14} /> {msg.notice}
          </div>
        )}
        {!msg.streaming && (msg.content || msg.error) && (
          <div className="actions">
            {n > 0 && (
              <button className={"cite-btn" + (active ? " on" : "")} onClick={onOpen}>
                <Svg d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5v14z" size={14} />
                See citations ({n})
              </button>
            )}
            <Badge msg={msg} />
            {msg.meta?.confidence != null && n > 0 && (
              <span className="conf" title="Best retrieval match (cosine similarity)">
                <Ring value={msg.meta.confidence} /> {msg.meta.confidence.toFixed(2)}
              </span>
            )}
            {msg.content && <CopyBtn text={msg.content} />}
          </div>
        )}
        {msg.error && <div className="err">{msg.error}</div>}
      </div>
    </div>
  );
}

function Citations({ msg, focus, onClose }) {
  const refs = useRef({});
  useEffect(() => {
    refs.current[focus]?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [focus, msg]);
  const pct = (s) => Math.round(Math.min(100, Math.max(6, ((s - 0.5) / 0.4) * 100)));
  return (
    <>
      <div className="sheet-scrim" onClick={onClose} />
      <aside className="panel" role="dialog" aria-label="Retrieved sources">
        <div className="grab" />
        <div className="panel-head">
          <div>
            <h3>Retrieved sources</h3>
            <p>
              Top {msg.sources.length} Help Centre chunks
              {msg.meta?.confidence != null && <> · best match {msg.meta.confidence.toFixed(2)}</>}
            </p>
          </div>
          <button className="icon" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </div>
        {msg.meta?.retrieval_query && msg.meta.retrieval_query !== msg.question && (
          <div className="rq">
            Searched for: <em>{msg.meta.retrieval_query}</em>
          </div>
        )}
        <div className="panel-list">
          {msg.sources.map((s) => (
            <article key={s.chunk_id} ref={(el) => (refs.current[s.rank] = el)} className={"src" + (focus === s.rank ? " focus" : "")}>
              <header>
                <span className="rank">{s.rank}</span>
                <div>
                  <div className="topic">{s.topic}</div>
                  <div className="sect">{s.section}</div>
                </div>
              </header>
              {s.question && <div className="q">{s.question}</div>}
              <div className="a">{s.answer}</div>
              <footer>
                {s.score != null && (
                  <span className="bar" title="Cosine similarity of the query and this chunk">
                    <b style={{ width: `${pct(s.score)}%` }} />
                    <small>similarity {s.score.toFixed(3)}</small>
                  </span>
                )}
                {s.bm25 != null && <small className="tag">keyword {s.bm25}</small>}
                {s.rerank != null && <small className="tag">rerank {s.rerank}</small>}
                <small className="tag id">{s.chunk_id}</small>
              </footer>
            </article>
          ))}
        </div>
      </aside>
    </>
  );
}

const STEPS = [
  { i: "🧹", t: "Clean", d: "1,434 FAQ rows → drop dead links, junk and duplicates; fix quotes and dashes." },
  { i: "✂️", t: "Chunk", d: "One question + answer per chunk with a “Section › Topic” breadcrumb." },
  { i: "🧬", t: "Embed", d: "BGE-small runs locally on CPU - free, private, no API. Stored in ChromaDB." },
  { i: "🎯", t: "Retrieve", d: "Typo fixer → cosine top-5. A confidence gate refuses off-topic questions." },
  { i: "🛡️", t: "Guard", d: "Input filter + hardened prompt: no poems, no code, no injections, no harmful asks." },
  { i: "✨", t: "Generate", d: "Gemini 2.5 Flash answers only from the excerpts and cites [n]. Repeats come from cache." },
];

function HowItWorks({ onClose }) {
  useEffect(() => {
    const k = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="modal-wrap" onClick={onClose}>
      <div className="modal" role="dialog" aria-label="How it works" onClick={(e) => e.stopPropagation()}>
        <button className="icon close" onClick={onClose} aria-label="Close">
          ✕
        </button>
        <h2>How it works</h2>
        <p className="sub">A retrieval-augmented generation (RAG) pipeline over the public Revolut Help Centre - built for learning.</p>
        <ol className="steps">
          {STEPS.map((s, i) => (
            <li key={s.t} style={{ "--d": `${i * 70}ms` }}>
              <span className="n">{s.i}</span>
              <div>
                <b>{s.t}</b>
                <span>{s.d}</span>
              </div>
            </li>
          ))}
        </ol>
        <div className="metrics">
          {[
            ["93%", "Hit@3"],
            ["97%", "Hit@5"],
            ["0.83", "MRR"],
            ["0.97", "Off-topic AUROC"],
          ].map(([v, l]) => (
            <div key={l}>
              <b>{v}</b>
              <span>{l}</span>
            </div>
          ))}
        </div>
        <p className="fine">Measured on a 130-question golden set (no LLM calls). Unofficial project - not affiliated with, endorsed by or connected to Revolut. Answers may be wrong or out of date; always check the official Help Centre.</p>
      </div>
    </div>
  );
}

function AccessGate({ onSubmit, onCancel }) {
  const [v, setV] = useState("");
  return (
    <div className="modal-wrap" onClick={onCancel}>
      <form
        className="modal gate"
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault();
          if (v.trim()) onSubmit(v.trim());
        }}
      >
        <Orb size={44} spin />
        <h2>Access code</h2>
        <p className="sub">This demo is shared privately to protect its free AI quota. Enter the code you were given.</p>
        <input autoFocus type="password" value={v} onChange={(e) => setV(e.target.value)} placeholder="Access code" autoComplete="off" />
        <div className="gate-row">
          <button type="button" className="ghost" onClick={onCancel}>Cancel</button>
          <button type="submit" className="new">Unlock</button>
        </div>
      </form>
    </div>
  );
}

function SampleCard({ q, i, onPick }) {
  const move = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty("--x", `${e.clientX - r.left}px`);
    e.currentTarget.style.setProperty("--y", `${e.clientY - r.top}px`);
  };
  return (
    <button className="card rise" style={{ "--d": `${120 + i * 55}ms` }} onMouseMove={move} onClick={() => onPick(q)}>
      <span className="em">{EMOJI[i % EMOJI.length]}</span>
      <span>{q}</span>
      <Svg d="M5 12h14M13 6l6 6-6 6" size={15} />
    </button>
  );
}

export default function App() {
  const [chats, setChats] = useState(loadChats);
  const [activeId, setActiveId] = useState(() => loadChats()[0]?.id ?? null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [samples, setSamples] = useState([]);
  const [health, setHealth] = useState(null);
  const [panel, setPanel] = useState(null); // { idx, focus }
  const [menu, setMenu] = useState(false);
  const [about, setAbout] = useState(false);
  const [ph, setPh] = useState(0);
  const [gate, setGate] = useState(null); // { text } - waiting for an access code
  const abortRef = useRef(null);
  const endRef = useRef(null);
  const taRef = useRef(null);

  const chat = useMemo(() => chats.find((c) => c.id === activeId), [chats, activeId]);
  const messages = chat?.messages ?? [];

  useEffect(() => {
    try {
      localStorage.setItem(STORE, JSON.stringify(chats));
    } catch {
      /* storage unavailable */
    }
  }, [chats]);

  // --- server liveness: wake-up probe + heartbeat (also feeds the "online" badge) ---
  const [srv, setSrv] = useState({ s: "checking", since: 0, live: null }); // s: checking | up | waking | down
  const [flash, setFlash] = useState(false); // brief "server is ready" confirmation after a wake-up
  const [, setTick] = useState(0);
  const srvRef = useRef("checking");
  useEffect(() => {
    srvRef.current = srv.s;
  }, [srv.s]);

  useEffect(() => {
    let dead = false;
    let timer;
    const probe = async () => {
      clearTimeout(timer);
      try {
        const live = await ping(4000);
        if (dead) return;
        setSrv((p) => {
          if (p.s === "waking" || p.s === "down") setFlash(true);
          return { s: "up", since: 0, live };
        });
        timer = setTimeout(probe, 20000); // heartbeat
      } catch {
        if (dead) return;
        setSrv((p) => {
          const since = p.since || Date.now();
          return { s: Date.now() - since > 180000 ? "down" : "waking", since, live: p.live };
        });
        timer = setTimeout(probe, 3000);
      }
    };
    probe();
    const onVisible = () => document.visibilityState === "visible" && probe();
    const onLeave = () => {
      abortRef.current?.abort(); // stop any in-flight answer so its slot is freed
      endSession(); // tab closed -> the server drops this session right away
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("pagehide", onLeave);
    window.addEventListener("pageshow", probe);
    return () => {
      dead = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("pagehide", onLeave);
      window.removeEventListener("pageshow", probe);
    };
  }, []);

  // countdown re-render while the server is starting; hide the "ready" flash after a moment
  useEffect(() => {
    if (srv.s !== "waking" && srv.s !== "down") return;
    const t = setInterval(() => setTick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [srv.s]);
  useEffect(() => {
    if (!flash) return;
    const t = setTimeout(() => setFlash(false), 3500);
    return () => clearTimeout(t);
  }, [flash]);

  // load samples + health once the backend answers (it may have been asleep at page load)
  useEffect(() => {
    if (srv.s !== "up" || health?.ok) return;
    getSamples().then((d) => setSamples(d.questions)).catch(() => {});
    getHealth().then(setHealth).catch(() => {});
  }, [srv.s, health]);

  // first message while the server sleeps: wait for it instead of failing
  const waitUp = useCallback(async (signal) => {
    const t0 = Date.now();
    while (Date.now() - t0 < 150000) {
      if (signal.aborted) throw Object.assign(new Error("aborted"), { name: "AbortError" });
      if (srvRef.current === "up") return true;
      await sleep(1500);
    }
    return false;
  }, []);

  // cursor-following glow (desktop only)
  useEffect(() => {
    let raf = 0;
    const move = (e) => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        document.documentElement.style.setProperty("--mx", `${e.clientX}px`);
        document.documentElement.style.setProperty("--my", `${e.clientY}px`);
      });
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => window.removeEventListener("pointermove", move);
  }, []);

  // rotating placeholder
  useEffect(() => {
    if (!samples.length) return;
    const t = setInterval(() => setPh((p) => (p + 1) % samples.length), 3600);
    return () => clearInterval(t);
  }, [samples.length]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  useEffect(() => {
    const ta = taRef.current;
    if (!ta) return;
    if (!input) {
      ta.style.height = ""; // empty: fall back to rows={1} (a long placeholder must not inflate scrollHeight)
      return;
    }
    ta.style.height = "0px"; // collapse first so scrollHeight reflects the content only
    ta.style.height = Math.min(Math.max(ta.scrollHeight, 28), 150) + "px";
  }, [input]);

  const patchLast = useCallback((id, fn) => {
    setChats((cs) =>
      cs.map((c) => {
        if (c.id !== id) return c;
        const m = [...c.messages];
        m[m.length - 1] = fn(m[m.length - 1]);
        return { ...c, messages: m, updated: Date.now() };
      })
    );
  }, []);

  const send = useCallback(
    async (text) => {
      text = text.trim();
      if (!text || busy) return;
      let id = activeId;
      const history = (chat?.messages ?? [])
        .filter((m) => m.content && !m.error)
        .slice(-6)
        .map((m) => ({ role: m.role, content: m.content }));
      const userMsg = { role: "user", content: text };
      const botMsg = { role: "assistant", content: "", streaming: true, question: text };
      if (!id || !chat) {
        id = uid();
        setChats((cs) => [{ id, title: text.slice(0, 48), messages: [userMsg, botMsg], updated: Date.now() }, ...cs]);
        setActiveId(id);
      } else {
        setChats((cs) => cs.map((c) => (c.id === id ? { ...c, messages: [...c.messages, userMsg, botMsg], updated: Date.now() } : c)));
      }
      setInput("");
      setBusy(true);
      setPanel(null);
      const ctl = new AbortController();
      abortRef.current = ctl;
      try {
        if (srvRef.current !== "up") {
          patchLast(id, (m) => ({ ...m, waiting: true }));
          const ok = await waitUp(ctl.signal);
          patchLast(id, (m) => ({ ...m, waiting: false }));
          if (!ok) throw Object.assign(new Error("down"), { kind: "down" });
        }
        await streamChat(
          text,
          history,
          (ev) => {
            if (ev.type === "token") patchLast(id, (m) => ({ ...m, content: m.content + ev.text }));
            else if (ev.type === "reset") patchLast(id, (m) => ({ ...m, content: "" }));
            else if (ev.type === "sources") patchLast(id, (m) => ({ ...m, sources: ev.sources }));
            else if (ev.type === "meta") patchLast(id, (m) => ({ ...m, meta: ev }));
            else if (ev.type === "notice") patchLast(id, (m) => ({ ...m, notice: ev.text }));
            else if (ev.type === "warning") patchLast(id, (m) => ({ ...m, warn: ev.code }));
            else if (ev.type === "error") patchLast(id, (m) => ({ ...m, error: `The backend hit an error while answering: ${ev.text || "unknown"}. Please try again.` }));
            else if (ev.type === "done") patchLast(id, (m) => ({ ...m, streaming: false, mode: ev.mode, ms: ev.ms, cached: ev.cached }));
          },
          ctl.signal
        );
      } catch (e) {
        if (e.name === "AccessError") {
          // roll the question back and ask for the code; the question is re-sent after unlocking
          setChats((cs) => cs.map((c) => (c.id === id ? { ...c, messages: c.messages.slice(0, -2) } : c)));
          setGate({ text });
        } else if (e.name !== "AbortError") {
          const msg = await explain(e);
          patchLast(id, (m) => ({ ...m, content: m.content && e.kind === "dropped" ? m.content : "", error: msg, waiting: false }));
        }
      } finally {
        patchLast(id, (m) => ({ ...m, streaming: false, waiting: false }));
        setBusy(false);
        abortRef.current = null;
      }
    },
    [activeId, busy, chat, patchLast, waitUp]
  );

  const newChat = () => {
    abortRef.current?.abort();
    setActiveId(null);
    setPanel(null);
    setMenu(false);
    setInput("");
  };
  const delChat = (id) => {
    setChats((cs) => cs.filter((c) => c.id !== id));
    if (id === activeId) newChat();
  };

  const onKey = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(input);
    }
  };

  const left = srv.since ? Math.max(0, WAKE_SECS - Math.floor((Date.now() - srv.since) / 1000)) : WAKE_SECS;
  const live = srv.live;
  const liveCls = srv.s === "up" ? (live && live.active >= live.max_active ? "busy" : "ok") : srv.s === "checking" ? "wait" : srv.s === "waking" ? "wait" : "off";
  const liveText = srv.s === "up" && live ? `${live.online} online${live.active ? ` · ${live.active}/${live.max_active} answering` : ""}` : srv.s === "waking" ? `waking up · ${left}s` : srv.s === "down" ? "offline" : "connecting…";
  const liveTip = srv.s === "up" && live
    ? `${live.online} browser tab(s) open right now. ${live.active} of ${live.max_active} answer slots in use. The free server can only write a few answers at once; closing a tab frees its session immediately.`
    : "Free hosting: the server sleeps after 15 minutes idle and takes about a minute to wake up.";
  const panelMsg = panel != null ? messages[panel.idx] : null;
  const status = health == null ? ["warn", "Connecting…"] : !health.ok ? ["off", "Backend offline"] : health.llm ? ["ok", "Gemini 2.5 Flash · local embeddings"] : ["warn", "Retrieval-only mode (no Gemini key)"];

  return (
    <div className={"app" + (panelMsg ? " with-panel" : "")}>
      <div className="bg" aria-hidden="true">
        <span className="blob b1" />
        <span className="blob b2" />
        <span className="blob b3" />
        <span className="grid" />
        <span className="cursor-glow" />
      </div>

      <aside className={"side" + (menu ? " open" : "")}>
        <div className="brand">
          <Orb size={34} spin />
          <div>
            <b>Help Assistant</b>
            <small>Unofficial · learning project</small>
          </div>
        </div>
        <button className="new" onClick={newChat}>
          <Svg d="M12 5v14M5 12h14" size={16} sw={2.4} /> New chat
        </button>
        <div className="hist-title">History</div>
        <nav className="hist">
          {chats.length === 0 && <div className="empty-h">Your conversations will appear here.</div>}
          {chats
            .slice()
            .sort((a, b) => b.updated - a.updated)
            .map((c) => (
              <div key={c.id} className={"h-item" + (c.id === activeId ? " on" : "")}>
                <button
                  className="h-main"
                  onClick={() => {
                    abortRef.current?.abort();
                    setActiveId(c.id);
                    setPanel(null);
                    setMenu(false);
                  }}
                >
                  {c.title}
                </button>
                <button className="h-del" onClick={() => delChat(c.id)} aria-label="Delete chat">
                  ✕
                </button>
              </div>
            ))}
        </nav>
        <button className="how" onClick={() => { setAbout(true); setMenu(false); }}>
          <Svg size={16}><circle cx="12" cy="12" r="9" /><path d="M12 8h.01M11 12h1v5h1" /></Svg>
          How it works
        </button>
        <div className="foot">
          <span className={"dot " + status[0]} />
          {status[1]}
          <div className="disc">Not affiliated with Revolut. Built on public Help Centre FAQs for educational purposes only.</div>
        </div>
      </aside>
      {menu && <div className="scrim" onClick={() => setMenu(false)} />}

      <main className="main">
        <header className="top">
          <button className="icon burger" onClick={() => setMenu(true)} aria-label="Menu">
            <Svg d="M4 7h16M4 12h16M4 17h10" size={20} />
          </button>
          <span className="t">{chat?.title ?? "New chat"}</span>
          <span className="pill" title="This project is not affiliated with Revolut">
            <Svg d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" size={13} />
            Unofficial · for learning only
          </span>
          <span className={"live " + liveCls} title={liveTip}>
            <i /> {liveText}
          </span>
        </header>

        {(srv.s === "waking" || srv.s === "down" || flash) && (
          <div className={"banner " + (flash && srv.s === "up" ? "ok" : srv.s === "down" ? "bad" : "")} role="status">
            {flash && srv.s === "up" ? (
              <b>✓ The server is awake - ask away.</b>
            ) : srv.s === "down" ? (
              <>
                <b>The backend isn't answering.</b> It may be down or out of free capacity. Still retrying every few seconds - you can also reload later.
              </>
            ) : (
              <>
                <b>Waking up the free server…</b> {left > 0 ? <>about <b className="cd">{left}s</b> left.</> : <>taking a little longer than usual, still trying.</>} Free hosting sleeps after 15 minutes without visitors; the first start takes ~1 minute. Your question will be sent automatically.
                <span className="prog"><i style={{ width: `${Math.min(100, ((WAKE_SECS - left) / WAKE_SECS) * 100)}%` }} /></span>
              </>
            )}
          </div>
        )}

        <div className="scroll">
          {messages.length === 0 ? (
            <div className="hero">
              <div className="hero-orb rise">
                <Orb size={76} spin />
              </div>
              <span className="eyebrow rise" style={{ "--d": "60ms" }}>
                <Svg d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z" size={13} /> RAG demo · unofficial · for learning only
              </span>
              <h1 className="rise" style={{ "--d": "100ms" }}>
                Ask the <span className="grad">Help Centre</span>
                <br />
                anything.
              </h1>
              <p className="rise" style={{ "--d": "150ms" }}>
                Cards, transfers, plans, crypto, security. Every answer is grounded in the public Revolut Help Centre and comes with its sources.
              </p>
              <div className="stats rise" style={{ "--d": "190ms" }}>
                <span><b>{(health?.chunks ?? 1434).toLocaleString("en-US")}</b> articles indexed</span>
                <span><b>0.97</b> hit@5</span>
                <span><b>100%</b> cited</span>
              </div>
              <div className="samples">
                {samples.map((q, i) => (
                  <SampleCard key={q} q={q} i={i} onPick={send} />
                ))}
              </div>
              <div className="know rise" style={{ "--d": "650ms" }}>
                <b>Good to know</b>
                <ul>
                  <li>⏱ This runs on a <b>free server</b>: after 15 idle minutes it sleeps, and the first visit takes about a minute to wake it.</li>
                  <li>👥 It writes only a few answers at the same time. If it's busy you'll see how many slots are taken - just retry.</li>
                  <li>⚡ A question that was asked before is answered instantly from cache.</li>
                  <li>🚪 Closing the tab ends your session straight away.</li>
                </ul>
              </div>
              <p className="legal rise" style={{ "--d": "700ms" }}>
                This is an independent educational project. It is <b>not affiliated with, endorsed by or connected to Revolut</b>. Answers can be wrong or outdated - check the official Help Centre. Never share card numbers, PINs or passwords here.
              </p>
            </div>
          ) : (
            <div className="thread">
              {messages.map((m, i) => (
                <Message
                  key={i}
                  msg={m}
                  active={panel?.idx === i}
                  onOpen={() => setPanel(panel?.idx === i ? null : { idx: i, focus: 1 })}
                  onCite={(n) => setPanel({ idx: i, focus: n })}
                />
              ))}
              <div ref={endRef} />
            </div>
          )}
        </div>

        <div className="composer">
          {messages.length > 0 && !busy && samples.length > 0 && (
            <div className="quick">
              {samples.filter((q) => !messages.some((m) => m.content === q)).slice(0, 5).map((q) => (
                <button key={q} onClick={() => send(q)}>
                  {q}
                </button>
              ))}
            </div>
          )}
          <div className="box">
            <textarea
              ref={taRef}
              rows={1}
              value={input}
              placeholder={samples[ph] ? `Try: ${samples[ph]}` : "Ask about your card, a transfer, your plan…"}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKey}
              maxLength={1000}
              aria-label="Your question"
            />
            {busy ? (
              <button className="send stop" onClick={() => abortRef.current?.abort()} aria-label="Stop">
                <Svg size={14}><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" /></Svg>
              </button>
            ) : (
              <button className="send" disabled={!input.trim()} onClick={() => send(input)} aria-label="Send">
                <Svg d="M12 19V5M5 12l7-7 7 7" size={18} sw={2.6} />
              </button>
            )}
          </div>
          <div className="mini">Unofficial learning project · not affiliated with Revolut · AI can make mistakes</div>
        </div>
      </main>

      {panelMsg?.sources?.length > 0 && <Citations msg={panelMsg} focus={panel.focus} onClose={() => setPanel(null)} />}
      {about && <HowItWorks onClose={() => setAbout(false)} />}
      {gate && (
        <AccessGate
          onCancel={() => setGate(null)}
          onSubmit={(code) => {
            setAccessCode(code);
            const t = gate.text;
            setGate(null);
            setTimeout(() => send(t), 0);
          }}
        />
      )}
    </div>
  );
}
