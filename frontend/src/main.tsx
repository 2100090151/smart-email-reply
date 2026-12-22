import { useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/instrument-sans";
import "./styles.css";
import { api, ApiError, Config, Me } from "./api";
import { Review } from "./Review";
import { Knowledge, Settings } from "./Pages";

type Page = "review" | "knowledge" | "settings";
const PAGES: [Page, string][] = [["review", "Replies"], ["knowledge", "Knowledge"], ["settings", "Settings"]];

function App() {
  const [config, setConfig] = useState<Config>();
  const [me, setMe] = useState<Me | null>();
  const [page, setPage] = useState<Page>("review");
  const [notice, setNotice] = useState(() => new URLSearchParams(location.search).get("error") ?? "");

  const load = useCallback(async () => {
    try {
      setMe(await api<Me>("/api/me"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null);
      else setNotice((e as Error).message);
    }
  }, []);

  useEffect(() => {
    history.replaceState(null, "", "/");
    api<Config>("/api/config").then(setConfig, (e) => setNotice(e.message));
    load();
  }, [load]);

  const bar = notice && (
    <div className="notice" role="alert"><span>{notice}</span><button className="link" onClick={() => setNotice("")}>Dismiss</button></div>
  );
  if (!config || me === undefined) return <>{bar}<p className="loading">Loading…</p></>;
  if (!me) return <>{bar}<SignIn config={config} onDemo={load} onError={setNotice} /></>;

  const broken = me.mailboxes.filter((m) => m.status === "reconnect");
  return (
    <div className="app">
      <header>
        <strong className="brand">ReplyDesk</strong>
        <nav aria-label="Main">
          {PAGES.map(([id, label]) => (
            <button key={id} aria-current={page === id ? "page" : undefined} onClick={() => { setPage(id); load(); }}>{label}</button>
          ))}
        </nav>
        <span className="who">{me.email}</span>
        <button className="link" onClick={async () => { await api("/auth/logout", "POST"); setMe(null); }}>Sign out</button>
      </header>
      {bar}
      {!me.ai && <div className="notice calm">Drafts for this account are written with simple rules, not AI. Read each one carefully before you send it.</div>}
      {broken.length > 0 && page !== "settings" && (
        <div className="notice"><span>{broken.map((m) => m.address).join(", ")} stopped syncing.</span><button className="link" onClick={() => setPage("settings")}>Reconnect</button></div>
      )}
      {page === "review" && <Review canRewrite={me.rewrite} hasMailbox={me.mailboxes.length > 0} onError={setNotice} goSettings={() => setPage("settings")} />}
      {page === "knowledge" && <Knowledge onError={setNotice} />}
      {page === "settings" && <Settings me={me} config={config} reload={load} onError={setNotice} onDeleted={() => setMe(null)} />}
    </div>
  );
}

function SignIn({ config, onDemo, onError }: { config: Config; onDemo: () => void; onError: (m: string) => void }) {
  return (
    <main className="signin">
      <div className="letter">
        <strong className="brand">ReplyDesk</strong>
        <h1>Replies drafted from your own documents. Sent when you say so.</h1>
        <p>Sign in with Google to connect your Gmail. The app reads new unread emails, writes a draft for the ones that need an answer, and waits for your approval.</p>
        <div className="row">
          {config.google
            ? <a className="btn primary" href="/auth/google/start">Continue with Google</a>
            : <p className="hint">Google sign-in isn't set up yet. The README has the steps.</p>}
          {config.demo && <button className={config.google ? "btn" : "btn primary"} onClick={() => api("/auth/demo", "POST").then(onDemo, (e) => onError(e.message))}>Try the demo inbox</button>}
        </div>
        <p className="hint">{config.microsoft && "You can add Outlook after signing in. "}<a href="/privacy">Privacy policy</a></p>
      </div>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
