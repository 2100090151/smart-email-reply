import { DragEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, Config, Doc, Me, when } from "./api";
import { applyTheme, Icon, readTheme, Theme, useUi } from "./ui";

const STARTERS: [string, string][] = [
  ["Prices", "Service or product:\nPrice:\nWhat it includes:\nWhat costs extra:"],
  ["Delivery times", "Usual delivery time:\nWhen the time starts:\nUrgent orders:"],
  ["Payment and refunds", "Advance payment:\nWays to pay:\nRefund rules:"],
  ["Working hours", "Days and hours:\nHoliday hours:\nHow to book a call:"],
];

export function Knowledge({ changed }: { changed: () => void }) {
  const ui = useUi();
  const [docs, setDocs] = useState<Doc[]>();
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [open, setOpen] = useState<{ id: number; text: string }>();
  const note = useRef<HTMLTextAreaElement>(null);
  const load = useCallback(() => api<Doc[]>("/api/documents").then(setDocs, (e) => ui.fail(e.message)), [ui]);
  useEffect(() => { load(); }, [load]);

  async function run(work: () => Promise<unknown>, message: string) {
    setBusy(true);
    try { await work(); ui.done(message); } catch (e) { ui.fail((e as Error).message); }
    await load();
    changed();
    setBusy(false);
  }
  const upload = (files: File[]) => files.length > 0 && run(async () => {
    for (const f of files) {
      const d = new FormData();
      d.append("file", f);
      try { await api("/api/documents/file", "POST", d); } catch (e) { throw new Error(`${f.name}: ${(e as Error).message}`); }
    }
  }, files.length === 1 ? `${files[0].name} added` : `${files.length} files added`);
  const save = (e: FormEvent) => { e.preventDefault(); run(async () => { await api("/api/documents/note", "POST", { title, text }); setTitle(""); setText(""); }, "Note saved"); };
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); if (!busy) upload([...e.dataTransfer.files]); };
  const remove = async (d: Doc) => {
    if (await ui.ask({ title: `Delete “${d.title}”?`, body: "New drafts will no longer use it. Replies you've already sent don't change.", action: "Delete" })) run(() => api(`/api/documents/${d.id}`, "DELETE"), "Deleted");
  };
  const read = async (id: number) => {
    if (open?.id === id) return setOpen(undefined);
    try { setOpen({ id, text: (await api<{ text: string }>(`/api/documents/${id}`)).text }); } catch (e) { ui.fail((e as Error).message); }
  };

  return (
    <main className="page wide">
      <h1>Knowledge</h1>
      <p className="lead">Drafts take their facts from here. Start with what people ask you most.</p>
      <div className="two">
        <form className="sheet" onSubmit={save}>
          <h2>Write a note</h2>
          <div className="row" role="group" aria-label="Start from an outline">
            {STARTERS.map(([t, body]) => <button type="button" className="chip" key={t} disabled={!!text.trim() && !STARTERS.some(([, b]) => b === text)} onClick={() => { setTitle(t); setText(body); note.current?.focus(); }}>{t}</button>)}
          </div>
          <label>Title<input value={title} maxLength={300} placeholder="Website prices" onChange={(e) => setTitle(e.target.value)} /></label>
          <label>What should replies say?<textarea ref={note} rows={8} value={text} placeholder="A 5-page website costs Rs 25,000 and takes 2 to 3 weeks." onChange={(e) => setText(e.target.value)} /></label>
          <button className="btn primary" disabled={busy || !title.trim() || !text.trim()}>Save note</button>
        </form>
        <div>
          <label className={`drop ${over ? "over" : ""} ${busy ? "off" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
            <Icon name="upload" /><b>{busy ? "Adding…" : "Drop files here, or choose them"}</b><small>PDF, Word, .txt or .md, up to 10 MB each</small>
            <input type="file" multiple accept=".pdf,.docx,.txt,.md" disabled={busy} onChange={(e) => { upload([...(e.target.files ?? [])]); e.target.value = ""; }} />
          </label>
          <h2>Saved {docs && docs.length > 0 && <span className="count">{docs.length}</span>}</h2>
          {docs?.length === 0 && <div className="empty"><b>Nothing saved yet</b><p>Until you add something, drafts can only promise a follow-up.</p></div>}
          <ul className="files">
            {docs?.map((d) => (
              <li key={d.id}>
                <div><button className="name" aria-expanded={open?.id === d.id} onClick={() => read(d.id)}><b>{d.title}</b><small>{d.passages} {d.passages === 1 ? "passage" : "passages"}, added {when(d.created_at)}</small></button>
                  <button className="link quiet" disabled={busy} onClick={() => remove(d)}>Delete</button></div>
                {open?.id === d.id && <p className="text">{open.text}</p>}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </main>
  );
}

const NAMES = { gmail: "Gmail", outlook: "Outlook", demo: "Demo inbox" };
const TONES = ["Friendly and professional. Short paragraphs.", "Warm and casual, like talking to a regular customer.", "Formal and brief. No small talk."];

export function Settings({ me, config, reload, onDeleted }: { me: Me; config: Config; reload: () => void; onDeleted: () => void }) {
  const ui = useUi();
  const saved = { name: me.name, tone: me.tone, signature: me.signature };
  const [style, setStyle] = useState(saved);
  const [theme, setTheme] = useState<Theme>(readTheme);
  const set = (k: keyof typeof style) => (e: { target: { value: string } }) => setStyle({ ...style, [k]: e.target.value });
  const dirty = JSON.stringify(style) !== JSON.stringify(saved);
  const fail = (e: Error) => ui.fail(e.message);
  const save = (e: FormEvent) => { e.preventDefault(); api("/api/me", "PUT", style).then(() => { ui.done("Saved. New drafts will use this."); reload(); }, fail); };
  const disconnect = async (id: number, address: string) => {
    if (await ui.ask({ title: `Disconnect ${address}?`, body: "Its emails and drafts are deleted from ReplyDesk. Your real mailbox doesn't change.", action: "Disconnect" })) api(`/api/mailboxes/${id}`, "DELETE").then(() => { ui.done("Mailbox disconnected"); reload(); }, fail);
  };
  const removeAccount = async () => {
    if (await ui.ask({ title: "Delete your account?", body: "Your mailboxes, emails, drafts and notes are deleted from ReplyDesk. This can't be undone.", action: "Delete account" })) api("/api/me", "DELETE").then(onDeleted, fail);
  };

  return (
    <main className="page">
      <h1>Settings</h1>
      <section>
        <h2>Mailboxes</h2>
        <ul className="files">
          {me.mailboxes.map((m) => (
            <li key={m.id}><div><span className="name"><b>{m.address}</b><small className={m.status === "active" ? "" : "badtext"}>{NAMES[m.provider]}. {m.error || (m.last_synced_at ? `Last checked ${when(m.last_synced_at)}` : "First check in progress")}</small></span>
              {m.status === "reconnect" && <a className="btn small" href={`/auth/${m.provider === "gmail" ? "google" : "microsoft"}/start`}>Reconnect</a>}
              <button className="link quiet" onClick={() => disconnect(m.id, m.address)}>Disconnect</button></div></li>
          ))}
        </ul>
        <div className="row">
          {config.google && <a className="btn" href="/auth/google/start">Add Gmail</a>}
          {config.microsoft && <a className="btn" href="/auth/microsoft/start">Add Outlook</a>}
        </div>
      </section>
      <section>
        <h2>How replies sound</h2>
        <form onSubmit={save}>
          <label>Your name<input value={style.name} maxLength={255} onChange={set("name")} /></label>
          {me.ai && <>
            <label>Tone<input value={style.tone} maxLength={500} onChange={set("tone")} /></label>
            <div className="row">{TONES.map((t) => <button type="button" key={t} className="chip" aria-pressed={style.tone === t} onClick={() => setStyle({ ...style, tone: t })}>{t.split(/[.,]/)[0]}</button>)}</div>
          </>}
          <label>Signature<textarea rows={3} value={style.signature} maxLength={2000} onChange={set("signature")} /></label>
          <button className="btn primary" disabled={!dirty || !style.name.trim()}>Save changes</button>
        </form>
      </section>
      <section>
        <h2>Appearance</h2>
        <div className="row" role="group" aria-label="Appearance">
          {(["system", "light", "dark"] as Theme[]).map((t) => <button key={t} className="chip" aria-pressed={theme === t} onClick={() => { setTheme(t); applyTheme(t); }}>{{ system: "Match my device", light: "Light", dark: "Dark" }[t]}</button>)}
        </div>
      </section>
      <section>
        <h2>Your data</h2>
        <p>Deleting your account removes everything ReplyDesk has stored for you. <a href="/privacy">Read the privacy policy</a></p>
        <div className="row"><button className="btn danger" onClick={removeAccount}>Delete account</button>
          <button className="btn onlysmall" onClick={async () => { await api("/auth/logout", "POST"); onDeleted(); }}>Sign out</button></div>
      </section>
    </main>
  );
}
