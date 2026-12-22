import { useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/archivo/standard.css";
import "./styles.css";
import { api, ApiError, Config, Me } from "./api";
import { Landing } from "./Landing";
import { Knowledge, Settings } from "./Pages";
import { Review } from "./Review";
import { applyTheme, Avatar, Icon, Mark, readTheme, UiProvider, useUi } from "./ui";

export type Page = "replies" | "knowledge" | "settings";
const PAGES: [Page, string][] = [["replies", "Replies"], ["knowledge", "Knowledge"], ["settings", "Settings"]];

applyTheme(readTheme());

function App() {
  const ui = useUi();
  const [config, setConfig] = useState<Config>();
  const [me, setMe] = useState<Me | null>();
  const [page, setPage] = useState<Page>("replies");
  const [waiting, setWaiting] = useState(0);

  const load = useCallback(async () => {
    try {
      setMe(await api<Me>("/api/me"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null);
      else ui.fail((e as Error).message);
    }
  }, [ui]);

  useEffect(() => {
    const problem = new URLSearchParams(location.search).get("error");
    if (problem) ui.fail(problem);
    history.replaceState(null, "", "/");
    api<Config>("/api/config").then(setConfig, (e) => ui.fail(e.message));
    load();
  }, [load, ui]);

  if (!config || me === undefined) return <div className="loading"><Mark /><p>Opening ReplyDesk…</p></div>;
  if (!me) return <Landing config={config} onDemo={load} />;

  const leave = () => { setMe(null); setPage("replies"); setWaiting(0); };
  const go = (p: Page) => { setPage(p); load(); };
  const broken = me.mailboxes.filter((m) => m.status === "reconnect");
  return (
    <div className="app">
      <aside className="rail">
        <span className="brand"><Mark />ReplyDesk</span>
        <nav aria-label="Main">
          {PAGES.map(([id, label]) => (
            <button key={id} aria-current={page === id ? "page" : undefined} onClick={() => go(id)}>
              <Icon name={id} /><span>{label}</span>{id === "replies" && waiting > 0 && <b aria-label={`${waiting} to review`}>{waiting}</b>}
            </button>
          ))}
        </nav>
        <div className="account">
          <Avatar name={me.name} />
          <span><b>{me.name}</b><small>{me.email}</small></span>
          <button className="iconbtn" aria-label="Sign out" title="Sign out" onClick={async () => { await api("/auth/logout", "POST"); leave(); }}><Icon name="out" /></button>
        </div>
      </aside>
      <div className="stage">
        {broken.length > 0 && page !== "settings" && (
          <div className="strip bad"><span>{broken.map((m) => m.address).join(", ")} stopped syncing.</span><button className="link" onClick={() => go("settings")}>Reconnect</button></div>
        )}
        {!me.ai && page === "replies" && <div className="strip">Drafts for this account use simple rules, not AI. Read each one carefully before you send it.</div>}
        {page === "replies" && <Review me={me} go={go} onWaiting={setWaiting} />}
        {page === "knowledge" && <Knowledge changed={load} />}
        {page === "settings" && <Settings me={me} config={config} reload={load} onDeleted={leave} />}
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<UiProvider><App /></UiProvider>);
