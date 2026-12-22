import { createContext, ReactNode, useCallback, useContext, useEffect, useRef, useState } from "react";

const PATHS = {
  replies: "M3 6.5h18v11H3zM3.5 7l8.5 6 8.5-6",
  knowledge: "M5 4h10l4 4v12H5zM14.5 4v4.5H19M8 13h8M8 16.5h5",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5",
  search: "M10.5 5a5.5 5.5 0 100 11 5.5 5.5 0 000-11zM15 15l5 5",
  refresh: "M19 8a8 8 0 10.8 6M19.5 3.5V8H15",
  back: "M14.5 5l-7 7 7 7",
  close: "M6 6l12 12M18 6L6 18",
  upload: "M12 16V5M7.5 9.5L12 5l4.5 4.5M5 19h14",
  out: "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
};
export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d={PATHS[name]} /></svg>;
}

export function Mark() {
  return <svg className="mark" viewBox="0 0 32 24" aria-hidden="true"><rect width="32" height="24" rx="3" /><path d="M3 5l13 9L29 5" /><path className="edge" d="M4 21h5M13.5 21h5M23 21h5" /></svg>;
}

/** The stamp that lands on a letter when it is sent. */
export function Postmark({ date, fresh }: { date: Date; fresh?: boolean }) {
  const day = date.toLocaleDateString("en-GB", { day: "2-digit", month: "short" });
  const time = date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return (
    <svg className={`postmark ${fresh ? "fresh" : ""}`} viewBox="0 0 170 92" role="img" aria-label={`Sent ${day}, ${time}`}>
      <circle cx="46" cy="46" r="41" /><circle cx="46" cy="46" r="29" />
      <text x="46" y="43">{day}</text><text x="46" y="57">{time}</text>
      <path id="arc" className="none" d="M12 46a34 34 0 0168 0" /><text className="ring"><textPath href="#arc" startOffset="50%">Sent</textPath></text>
      <path d="M92 24q10-7 19 0t19 0 19 0 19 0M94 38q10-7 19 0t19 0 19 0 17 0M94 52q10-7 19 0t19 0 19 0 17 0M92 66q10-7 19 0t19 0 19 0 19 0" />
    </svg>
  );
}

export function Avatar({ name }: { name: string }) {
  const letters = name.replace(/[^\p{L}\p{N} ]/gu, " ").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
  const tone = [...name].reduce((n, c) => (n * 31 + c.charCodeAt(0)) % 5, 0);
  return <span className={`avatar tone${tone}`} aria-hidden="true">{letters}</span>;
}

type Ask = { title: string; body: string; action: string };
type Ui = { done: (m: string) => void; fail: (m: string) => void; ask: (a: Ask) => Promise<boolean> };
const Context = createContext<Ui>(null!);
export const useUi = () => useContext(Context);

export function UiProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ text: string; bad: boolean; id: number }>();
  const [ask, setAsk] = useState<Ask & { reply: (ok: boolean) => void }>();
  const dialog = useRef<HTMLDialogElement>(null);

  // Confirmations fade; problems stay until they are dismissed.
  useEffect(() => {
    if (!toast || toast.bad) return;
    const t = setTimeout(() => setToast(undefined), 4000);
    return () => clearTimeout(t);
  }, [toast]);
  useEffect(() => { if (ask) dialog.current?.showModal(); }, [ask]);

  const done = useCallback((text: string) => setToast({ text, bad: false, id: Date.now() }), []);
  const fail = useCallback((text: string) => setToast({ text, bad: true, id: Date.now() }), []);
  const question = useCallback((a: Ask) => new Promise<boolean>((reply) => setAsk({ ...a, reply })), []);
  const [ui] = useState<Ui>({ done, fail, ask: question });
  const answer = (ok: boolean) => { ask?.reply(ok); dialog.current?.close(); setAsk(undefined); };

  return (
    <Context.Provider value={ui}>
      {children}
      {toast && (
        <div key={toast.id} className={`toast ${toast.bad ? "bad" : ""}`} role={toast.bad ? "alert" : "status"}>
          <span>{toast.text}</span><button className="iconbtn" aria-label="Dismiss" onClick={() => setToast(undefined)}><Icon name="close" /></button>
        </div>
      )}
      {ask && (
        <dialog ref={dialog} onCancel={(e) => { e.preventDefault(); answer(false); }} aria-labelledby="ask">
          <h2 id="ask">{ask.title}</h2><p>{ask.body}</p>
          <div className="row"><button className="btn danger" onClick={() => answer(true)}>{ask.action}</button><button className="btn" autoFocus onClick={() => answer(false)}>Keep it</button></div>
        </dialog>
      )}
    </Context.Provider>
  );
}

export type Theme = "system" | "light" | "dark";
export function readTheme(): Theme {
  try { return (localStorage.getItem("theme") as Theme) || "system"; } catch { return "system"; }
}
export function applyTheme(t: Theme) {
  if (t === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
  try { localStorage.setItem("theme", t); } catch { /* the choice just won't be remembered */ }
}
