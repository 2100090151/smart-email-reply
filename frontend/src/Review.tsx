import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, ApiError, at, Email, List, Me, Row, View, when } from "./api";
import type { Page } from "./main";
import { Avatar, Icon, Postmark, useUi } from "./ui";

const VIEWS: [View, string][] = [["review", "To review"], ["sent", "Sent"], ["skipped", "Skipped"], ["discarded", "Discarded"]];
const EMPTY: Record<View, [string, string]> = {
  review: ["You're all caught up", "New emails that need an answer show up here with a draft."],
  sent: ["Nothing sent yet", "Replies you approve are kept here."],
  skipped: ["Nothing skipped", "Newsletters, thank-you notes and automatic emails land here. You can still ask for a draft."],
  discarded: ["Nothing discarded", "Drafts you discard are kept here in case you change your mind."],
};

function label(r: Row): [string, string] {
  if (r.status === "queued" || r.status === "processing") return ["Writing a draft", "busy"];
  if (r.status === "sending") return ["Sending", "busy"];
  if (r.status === "failed") return ["Needs attention", "bad"];
  if (r.status === "needs_review") return r.grounded ? ["Ready", "good"] : ["Check facts", "warn"];
  return [r.status === "sent" ? "Sent" : r.category || "Skipped", ""];
}

export function Review({ me, go, onWaiting }: { me: Me; go: (p: Page) => void; onWaiting: (n: number) => void }) {
  const ui = useUi();
  const [view, setView] = useState<View>("review");
  const [list, setList] = useState<List>();
  const [openId, setOpenId] = useState<number>();
  const [query, setQuery] = useState("");
  const [checking, setChecking] = useState(false);

  const load = useCallback(async () => {
    try {
      const next = await api<List>(`/api/emails?view=${view}`);
      setList(next);
      onWaiting(next.counts.review);
    } catch (e) { if (e instanceof ApiError && e.status) ui.fail(e.message); }
  }, [view, ui, onWaiting]);

  useEffect(() => {
    load();
    // Only while the tab is visible, so a forgotten tab doesn't keep the database awake.
    const visible = () => { if (!document.hidden) load(); };
    const t = setInterval(visible, 4000);
    document.addEventListener("visibilitychange", visible);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", visible); };
  }, [load]);

  if (me.mailboxes.length === 0) return (
    <main className="page"><h1>Connect a mailbox</h1><p>ReplyDesk needs a mailbox before it can draft anything.</p><button className="btn primary" onClick={() => go("settings")}>Open settings</button></main>
  );

  const check = async () => {
    setChecking(true);
    try { await api("/api/sync", "POST"); await new Promise((r) => setTimeout(r, 2500)); await load(); }
    catch (e) { ui.fail((e as Error).message); }
    setChecking(false);
  };
  const q = query.trim().toLowerCase();
  const rows = list?.emails.filter((r) => !q || `${r.from_name} ${r.from_addr} ${r.subject}`.toLowerCase().includes(q));
  const next = view === "review" ? list?.emails.find((r) => r.id !== openId && r.status === "needs_review") : undefined;

  return (
    <main className={`desk ${openId ? "reading" : ""}`}>
      <section className="tray" aria-label="Emails">
        <div className="trayhead">
          <h1>Replies</h1>
          <button className={`iconbtn ${checking ? "spin" : ""}`} disabled={checking} aria-label="Check for new email" title="Check for new email" onClick={check}><Icon name="refresh" /></button>
        </div>
        <label className="search"><Icon name="search" /><input type="search" placeholder="Search name or subject" aria-label="Search emails" value={query} onChange={(e) => setQuery(e.target.value)} /></label>
        <div className="tabs">
          {VIEWS.map(([id, name]) => (
            <button key={id} aria-pressed={view === id} onClick={() => { if (id !== view) { setView(id); setList(undefined); setOpenId(undefined); } }}>
              {name}{list && list.counts[id] > 0 && <b>{list.counts[id]}</b>}
            </button>
          ))}
        </div>
        {me.documents === 0 && (
          <div className="nudge"><b>Add your first note</b><p>Without your prices and answers, drafts can only promise a follow-up.</p><button className="btn small" onClick={() => go("knowledge")}>Add a note</button></div>
        )}
        {!rows && <ul aria-hidden="true">{[0, 1, 2].map((i) => <li key={i} className="ghost" />)}</ul>}
        {rows?.length === 0 && (
          <div className="empty">{q ? <><b>No match for “{query.trim()}”</b><p>Try a shorter word, or look under another tab.</p></> : <><b>{EMPTY[view][0]}</b><p>{EMPTY[view][1]}</p></>}</div>
        )}
        <ul>
          {rows?.map((r) => {
            const [text, kind] = label(r);
            return (
              <li key={r.id}>
                <button className="slip" aria-current={openId === r.id ? "true" : undefined} onClick={() => setOpenId(r.id)}>
                  <Avatar name={r.from_name || r.from_addr} />
                  <span className="from">{r.from_name || r.from_addr}</span><time>{when(r.received_at)}</time>
                  <span className="subject">{r.subject || "(no subject)"}</span>
                  <span className={`state ${kind}`}>{text}</span>
                </button>
              </li>
            );
          })}
        </ul>
      </section>
      {openId
        ? <Detail key={openId} id={openId} canRewrite={me.rewrite} status={list?.emails.find((e) => e.id === openId)?.status} close={() => setOpenId(undefined)} next={next ? () => setOpenId(next.id) : undefined} changed={load} />
        : <section className="detail blank"><p>{list && list.counts.review > 0 && view === "review" ? "Pick an email to read its draft." : "Pick an email to read it."}</p></section>}
    </main>
  );
}

type DetailProps = { id: number; canRewrite: boolean; status?: string; close: () => void; next?: () => void; changed: () => void };

function Detail({ id, canRewrite, status, close, next, changed }: DetailProps) {
  const ui = useUi();
  const [email, setEmail] = useState<Email>();
  const [body, setBody] = useState("");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState("");
  const [fresh, setFresh] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);

  const show = useCallback((e: Email) => { setEmail(e); setBody(e.draft); }, []);

  // Reload when the background worker moves this email on. The user's own edits are kept otherwise.
  useEffect(() => {
    if (!busy) api<Email>(`/api/emails/${id}`).then((e) => setEmail((old) => {
      if (!old || old.status !== e.status) setBody(e.draft);
      return e;
    }), (e) => ui.fail(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, status]);

  // The letter grows with its text, so there is one scrollbar on the page and none inside the letter.
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const fit = () => { el.style.height = "auto"; el.style.height = `${el.scrollHeight + 2}px`; };
    fit();
    addEventListener("resize", fit);
    return () => removeEventListener("resize", fit);
  }, [body, email?.status]);

  if (!email) return <section className="detail blank"><p>Opening…</p></section>;

  async function act(path: string, data?: unknown) {
    setBusy(path);
    try {
      const result = await api<Email>(`/api/emails/${id}/${path}`, "POST", data);
      if (path === "redo") show(await api<Email>(`/api/emails/${id}`));
      else show(result);
      if (path === "revise") setFeedback("");
      if (path === "discard") ui.done("Draft discarded");
      if (path === "approve" && result.status === "sent") { setFresh(true); ui.done(`Reply sent to ${result.reply_to}`); }
    } catch (e) { ui.fail((e as Error).message); }
    setBusy("");
    changed();
  }

  const reviewing = email.status === "needs_review";
  const sent = email.status === "sent";
  const working = ["queued", "processing", "sending"].includes(email.status);
  const edited = reviewing && body !== email.draft;
  return (
    <section className="detail" aria-label="Email and reply">
      <button className="link back" onClick={close}><Icon name="back" />All replies</button>
      <div className="thread">
        <article className="incoming">
          <h2>{email.subject || "(no subject)"}</h2>
          <div className="sender"><Avatar name={email.from_name || email.from_addr} /><span><b>{email.from_name || email.from_addr}</b><small>{email.from_addr} to {email.mailbox}</small></span><time>{when(email.received_at)}</time></div>
          <div className="text">{email.body || "(This email has no text.)"}</div>
        </article>

        {email.error && <div className="alert bad">{email.error}</div>}
        {working && <div className="letter writing" role="status"><p>{email.status === "sending" ? "Sending your reply…" : "Reading the email and checking your notes…"}</p><i /><i /><i /></div>}

        {(reviewing || sent) && (
          <div className={`letter ${sent ? "sent" : ""}`}>
            {sent && <Postmark date={email.sent_at ? at(email.sent_at) : new Date()} fresh={fresh} />}
            <div className="letterhead"><h3>{sent ? "Your reply" : "Draft reply"}</h3><span>To {email.reply_to}</span></div>
            {email.reply_to !== email.from_addr && <div className="alert">This reply goes to a different address than the sender's. Check it before you send.</div>}
            {reviewing && email.concerns.length > 0 && <div className="alert"><b>Check before sending</b><ul>{email.concerns.map((c) => <li key={c}>{c}</li>)}</ul></div>}
            {reviewing
              ? <textarea ref={box} aria-label="Reply text" value={body} disabled={!!busy} onChange={(e) => setBody(e.target.value)} />
              : <div className="text">{email.draft}</div>}
            {reviewing && (
              <div className="actions">
                <button className="btn primary" disabled={!!busy || !body.trim()} onClick={() => act("approve", { body })}>{busy === "approve" ? "Sending…" : "Approve and send"}</button>
                <button className="btn" disabled={!!busy} onClick={() => act("discard")}>Discard</button>
                {edited && !busy && <button className="link" onClick={() => setBody(email.draft)}>Undo my edits</button>}
              </div>
            )}
          </div>
        )}

        {reviewing && canRewrite && (
          <form className="rewrite" onSubmit={(e) => { e.preventDefault(); act("revise", { body, feedback }); }}>
            <label htmlFor="feedback">Want it different?</label>
            <div className="row">{["Make it shorter", "More friendly", "More formal"].map((t) => <button type="button" key={t} className="chip" disabled={!!busy} onClick={() => setFeedback(t)}>{t}</button>)}</div>
            <div className="join"><input id="feedback" placeholder="Say what to change" value={feedback} disabled={!!busy} onChange={(e) => setFeedback(e.target.value)} /><button className="btn" disabled={!!busy || !feedback.trim() || !body.trim()}>{busy === "revise" ? "Rewriting…" : "Rewrite"}</button></div>
          </form>
        )}

        {["skipped", "discarded", "failed"].includes(email.status) && (
          <div className="outcome">
            <p>{email.status === "skipped" ? `Skipped: ${email.summary.replace(/\.$/, "")}.` : email.status === "discarded" ? "You discarded this draft." : "This email doesn't have a draft yet."}</p>
            <button className="btn" disabled={!!busy} onClick={() => act("redo")}>{email.status === "failed" ? "Try again" : "Write a draft"}</button>
          </div>
        )}
        {(sent || email.status === "discarded") && next && <button className="btn" onClick={next}>Open the next draft</button>}
      </div>

      {(email.sources.length > 0 || email.steps.length > 0) && (
        <aside className="proof">
          {email.sources.length > 0 && <><h3>Facts used</h3>{email.sources.map((s, i) => <details key={i} open={i === 0}><summary>{s.title}</summary><p>{s.text}</p></details>)}</>}
          {email.steps.length > 0 && <><h3>What happened</h3><ol>{email.steps.map((s, i) => <li key={i}>{s}</li>)}</ol></>}
        </aside>
      )}
    </section>
  );
}
