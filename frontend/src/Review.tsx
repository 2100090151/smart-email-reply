import { useCallback, useEffect, useState } from "react";
import { api, ApiError, Email, List, Row, View, when } from "./api";

const VIEWS: [View, string][] = [["review", "To review"], ["sent", "Sent"], ["skipped", "Skipped"], ["discarded", "Discarded"]];
const EMPTY: Record<View, string> = {
  review: "Nothing to review. New emails that need an answer will show up here with a draft.",
  sent: "Replies you approve will be listed here.",
  skipped: "Newsletters, thank-you notes and automatic emails will be listed here.",
  discarded: "Drafts you discard will be listed here.",
};

function label(r: Row): [string, string] {
  if (r.status === "queued" || r.status === "processing") return ["Writing…", ""];
  if (r.status === "sending") return ["Sending…", ""];
  if (r.status === "failed") return ["Needs attention", "bad"];
  if (r.status === "needs_review") return r.grounded ? ["Ready", "good"] : ["Check facts", "warn"];
  return [r.category, ""];
}

type Props = { canRewrite: boolean; hasMailbox: boolean; onError: (m: string) => void; goSettings: () => void };

export function Review({ canRewrite, hasMailbox, onError, goSettings }: Props) {
  const [view, setView] = useState<View>("review");
  const [list, setList] = useState<List>();
  const [openId, setOpenId] = useState<number>();

  const load = useCallback(async () => {
    try { setList(await api<List>(`/api/emails?view=${view}`)); }
    catch (e) { if (e instanceof ApiError && e.status) onError(e.message); }
  }, [view, onError]);

  useEffect(() => {
    load();
    // Only while the tab is visible, so a forgotten tab doesn't keep the database awake.
    const visible = () => { if (!document.hidden) load(); };
    const t = setInterval(visible, 4000);
    document.addEventListener("visibilitychange", visible);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", visible); };
  }, [load]);

  if (!hasMailbox) return (
    <main className="page"><h1>Connect a mailbox</h1><p>There's no mailbox to check yet.</p><button className="btn primary" onClick={goSettings}>Open settings</button></main>
  );

  return (
    <main className={`desk ${openId ? "reading" : ""}`}>
      <section className="list" aria-label="Emails">
        <div className="tabs">
          {VIEWS.map(([id, name]) => (
            <button key={id} aria-pressed={view === id} onClick={() => { setView(id); setList(undefined); setOpenId(undefined); }}>
              {name}{list && list.counts[id] > 0 && <b>{list.counts[id]}</b>}
            </button>
          ))}
        </div>
        {list && list.emails.length === 0 && <p className="empty">{EMPTY[view]}</p>}
        <ul>
          {list?.emails.map((r) => {
            const [text, kind] = label(r);
            return (
              <li key={r.id}>
                <button aria-current={openId === r.id ? "true" : undefined} onClick={() => setOpenId(r.id)}>
                  <span className="top"><span className="from">{r.from_name || r.from_addr}</span><time>{when(r.received_at)}</time></span>
                  <span className="subject">{r.subject || "(no subject)"}</span>
                  <span className={`state ${kind}`}>{text}</span>
                </button>
              </li>
            );
          })}
        </ul>
        <button className="link refresh" onClick={() => api("/api/sync", "POST").then(load, (e) => onError(e.message))}>Check for new email</button>
      </section>
      {openId
        ? <Detail canRewrite={canRewrite} key={openId} id={openId} status={list?.emails.find((e) => e.id === openId)?.status} close={() => setOpenId(undefined)} changed={load} onError={onError} />
        : <section className="detail blank"><p>Choose an email to see its draft.</p></section>}
    </main>
  );
}

function Detail({ canRewrite, id, status, close, changed, onError }: { canRewrite: boolean; id: number; status?: string; close: () => void; changed: () => void; onError: (m: string) => void }) {
  const [email, setEmail] = useState<Email>();
  const [body, setBody] = useState("");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState("");

  const show = useCallback((e: Email) => { setEmail(e); setBody(e.draft); }, []);

  // Reload when the background worker moves this email on. The user's own edits are kept otherwise.
  useEffect(() => {
    if (!busy) api<Email>(`/api/emails/${id}`).then((e) => setEmail((old) => {
      if (!old || old.status !== e.status) setBody(e.draft);
      return e;
    }), (e) => onError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, status]);

  if (!email) return <section className="detail blank"><p>Loading…</p></section>;

  async function act(name: string, path: string, data?: unknown) {
    setBusy(name);
    try {
      const next = await api<Email>(`/api/emails/${id}/${path}`, "POST", data);
      if (path === "redo") show(await api<Email>(`/api/emails/${id}`));
      else show(next);
      if (path === "revise") setFeedback("");
    } catch (e) { onError((e as Error).message); }
    setBusy("");
    changed();
  }

  const reviewing = email.status === "needs_review";
  const working = ["queued", "processing", "sending"].includes(email.status);
  return (
    <section className="detail" aria-label="Email and reply">
      <button className="link back" onClick={close}>Back to list</button>
      <h1>{email.subject || "(no subject)"}</h1>
      <p className="meta">{email.from_name} &lt;{email.from_addr}&gt; to {email.mailbox}, {when(email.received_at)}</p>
      <div className="incoming">{email.body || "(This email has no text.)"}</div>

      {email.error && <div className="notice">{email.error}</div>}
      {working && <p className="working" role="status">{email.status === "sending" ? "Sending…" : "Reading the email and checking your documents…"}</p>}

      {(reviewing || email.status === "sent") && (
        <div className="letter">
          <div className="lettertop"><h2>{reviewing ? "Draft reply" : "Reply sent"}</h2><span>To {email.reply_to}</span></div>
          {email.reply_to !== email.from_addr && <p className="concern">This reply goes to a different address than the sender's.</p>}
          {reviewing && email.concerns.length > 0 && (
            <div className="concern"><b>Check before sending</b><ul>{email.concerns.map((c) => <li key={c}>{c}</li>)}</ul></div>
          )}
          {reviewing ? (
            <>
              <textarea aria-label="Reply text" value={body} disabled={!!busy} onChange={(e) => setBody(e.target.value)} rows={Math.min(22, Math.max(8, body.split("\n").length + 3))} />
              <div className="row">
                <button className="btn primary" disabled={!!busy || !body.trim()} onClick={() => act("approve", "approve", { body })}>{busy === "approve" ? "Sending…" : "Approve and send"}</button>
                <button className="btn" disabled={!!busy} onClick={() => act("discard", "discard")}>Discard</button>
              </div>
              {canRewrite && <form className="revise" onSubmit={(e) => { e.preventDefault(); act("revise", "revise", { body, feedback }); }}>
                <input aria-label="What should change" placeholder="Ask for a change, e.g. make it shorter" value={feedback} disabled={!!busy} onChange={(e) => setFeedback(e.target.value)} />
                <button className="btn" disabled={!!busy || !feedback.trim() || !body.trim()}>{busy === "revise" ? "Rewriting…" : "Rewrite"}</button>
              </form>}
            </>
          ) : <div className="sentbody">{email.draft}</div>}
        </div>
      )}

      {["skipped", "discarded", "failed"].includes(email.status) && (
        <div className="row">
          <span>{email.status === "skipped" ? `No draft: ${email.summary}.` : email.status === "discarded" ? "You discarded this draft." : ""}</span>
          <button className="btn" disabled={!!busy} onClick={() => act("redo", "redo")}>{email.status === "failed" ? "Try again" : "Write a draft"}</button>
        </div>
      )}

      {email.sources.length > 0 && (
        <details><summary>Passages used from your documents ({email.sources.length})</summary>
          {email.sources.map((s, i) => <blockquote key={i}><b>{s.title}</b><p>{s.text}</p></blockquote>)}
        </details>
      )}
      {email.steps.length > 0 && (
        <details><summary>How the agent got here</summary><ol className="steps">{email.steps.map((s, i) => <li key={i}>{s}</li>)}</ol></details>
      )}
    </section>
  );
}
