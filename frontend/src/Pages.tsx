import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, Config, Doc, Me, when } from "./api";

export function Knowledge({ onError }: { onError: (m: string) => void }) {
  const [docs, setDocs] = useState<Doc[]>();
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api<Doc[]>("/api/documents").then(setDocs, (e) => onError(e.message)), [onError]);
  useEffect(() => { load(); }, [load]);

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    try { await work(); await load(); } catch (e) { onError((e as Error).message); }
    setBusy(false);
  }
  const upload = (files: FileList | null) => files && run(async () => {
    for (const f of files) { const d = new FormData(); d.append("file", f); await api("/api/documents/file", "POST", d); }
  });
  const note = (e: FormEvent) => { e.preventDefault(); run(async () => { await api("/api/documents/note", "POST", { title, text }); setTitle(""); setText(""); }); };

  return (
    <main className="page">
      <h1>Knowledge</h1>
      <p>Drafts use facts from these documents only. Add your prices, services, policies and common answers.</p>
      <label className={`btn primary ${busy ? "off" : ""}`}>{busy ? "Adding…" : "Upload files"}
        <input type="file" multiple accept=".pdf,.docx,.txt,.md" disabled={busy} onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
      </label>
      <p className="hint">PDF, Word, .txt or .md, up to 10 MB each.</p>
      {docs?.length === 0 && <p className="empty">No documents yet. Without them, drafts can only promise a follow-up.</p>}
      <ul className="rows">
        {docs?.map((d) => (
          <li key={d.id}><span><b>{d.title}</b><small>Added {when(d.created_at)}</small></span>
            <button className="link" disabled={busy} onClick={() => confirm(`Delete “${d.title}”?`) && run(() => api(`/api/documents/${d.id}`, "DELETE"))}>Delete</button></li>
        ))}
      </ul>
      <h2>Write a note</h2>
      <form onSubmit={note}>
        <label>Title<input value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} placeholder="Delivery times" /></label>
        <label>Text<textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} /></label>
        <button className="btn" disabled={busy || !title.trim() || !text.trim()}>Save note</button>
      </form>
    </main>
  );
}

const NAMES = { gmail: "Gmail", outlook: "Outlook", demo: "Demo inbox" };

export function Settings({ me, config, reload, onError, onDeleted }: { me: Me; config: Config; reload: () => void; onError: (m: string) => void; onDeleted: () => void }) {
  const [style, setStyle] = useState({ name: me.name, tone: me.tone, signature: me.signature });
  const [saved, setSaved] = useState(false);
  const set = (k: keyof typeof style) => (e: { target: { value: string } }) => { setSaved(false); setStyle({ ...style, [k]: e.target.value }); };
  const save = (e: FormEvent) => { e.preventDefault(); api("/api/me", "PUT", style).then(() => { setSaved(true); reload(); }, (x) => onError(x.message)); };
  const remove = (id: number, address: string) => confirm(`Disconnect ${address}? Its emails and drafts will be deleted from this app. Your real mailbox isn't changed.`)
    && api(`/api/mailboxes/${id}`, "DELETE").then(reload, (x) => onError(x.message));

  return (
    <main className="page">
      <h1>Mailboxes</h1>
      <ul className="rows">
        {me.mailboxes.map((m) => (
          <li key={m.id}><span><b>{m.address}</b><small>{NAMES[m.provider]}. {m.error || (m.last_synced_at ? `Last checked ${when(m.last_synced_at)}` : "First check in progress")}</small></span>
            {m.status === "reconnect" && <a className="link" href={`/auth/${m.provider === "gmail" ? "google" : "microsoft"}/start`}>Reconnect</a>}
            <button className="link" onClick={() => remove(m.id, m.address)}>Disconnect</button></li>
        ))}
      </ul>
      <div className="row">
        {config.google && <a className="btn" href="/auth/google/start">Add Gmail</a>}
        {config.microsoft && <a className="btn" href="/auth/microsoft/start">Add Outlook</a>}
        {!config.google && !config.microsoft && <p className="hint">Gmail and Outlook aren't set up on this server yet. The README has the steps.</p>}
      </div>

      <h2>How replies sound</h2>
      <form onSubmit={save}>
        <label>Your name<input value={style.name} maxLength={255} onChange={set("name")} /></label>
        <label>Tone<input value={style.tone} maxLength={500} onChange={set("tone")} /></label>
        <label>Signature<textarea rows={3} value={style.signature} maxLength={2000} onChange={set("signature")} /></label>
        <div className="row"><button className="btn primary" disabled={!style.name.trim()}>Save</button><span role="status">{saved && "Saved. New drafts will use this."}</span></div>
      </form>

      <h2>Delete account</h2>
      <p>This removes your mailboxes, emails, drafts and documents from this app.</p>
      <button className="btn danger" onClick={() => confirm("Delete your account and all its data? This can't be undone.") && api("/api/me", "DELETE").then(onDeleted, (x) => onError(x.message))}>Delete account</button>
    </main>
  );
}
