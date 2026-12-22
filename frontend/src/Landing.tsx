import { useState } from "react";
import { api, Config } from "./api";
import { Mark, Postmark, useUi } from "./ui";

export function Landing({ config, onDemo }: { config: Config; onDemo: () => void }) {
  const ui = useUi();
  const enter = () => api("/auth/demo", "POST").then(onDemo, (e) => ui.fail(e.message));
  const start = (
    <div className="row">
      {config.google && <a className="btn primary big" href="/auth/google/start">Continue with Google</a>}
      {config.demo && <button className={`btn big ${config.google ? "" : "primary"}`} onClick={enter}>Try the demo inbox</button>}
      {!config.google && !config.demo && <p className="hint">Google sign-in isn't set up on this server yet. The README has the steps.</p>}
    </div>
  );
  return (
    <div className="landing">
      <header><span className="brand"><Mark />ReplyDesk</span></header>
      <main>
        <section className="hero">
          <div>
            <h1>Your inbox, answered from your own notes.</h1>
            <p className="lead">ReplyDesk reads new questions in your Gmail and writes each reply using the prices, policies and answers you've saved. You read it, change what you like, and send it.</p>
            {start}
            {config.google && <p className="hint">On Google's screen, tick both Gmail boxes: one to read new emails, one to send the replies you approve.</p>}
          </div>
          <Specimen />
        </section>
        <section className="how">
          <h2>How a reply gets written</h2>
          <ol>
            <li><h3>Save what you know</h3><p>Upload a price list or policy, or type a short note. PDF, Word and text files work.</p></li>
            <li><h3>New questions get a draft</h3><p>Newsletters and automatic emails are left alone. If your notes don't cover something, the draft says you'll follow up.</p></li>
            <li><h3>You send it</h3><p>Every reply waits for you. Nothing goes out until you press “Approve and send”.</p></li>
          </ol>
        </section>
      </main>
      <footer><a href="/privacy">Privacy policy</a><span>Disconnect your mailbox or delete your data at any time in Settings.</span></footer>
    </div>
  );
}

/** A working example: approving it stamps the letter, exactly as it does in the app. */
function Specimen() {
  const [sent, setSent] = useState<Date>();
  return (
    <div className="specimen" aria-label="Example of an email and its drafted reply">
      <div className="ask"><b>Kavya, about a bakery website</b><p>How much is a site with about 5 pages, and how long does it take?</p></div>
      <div className="letter">
        {sent && <Postmark date={sent} fresh />}
        <p className="greeting">Hi Kavya,</p>
        <p>A website with up to 5 pages costs <mark>Rs 25,000</mark>, and delivery takes <mark>2 to 3 weeks</mark> once we have your content.</p>
        <p>Shall I send you the next steps?</p>
        <div className="row">
          {sent ? <button className="btn" onClick={() => setSent(undefined)}>Reset the example</button> : <button className="btn primary" onClick={() => setSent(new Date())}>Approve and send</button>}
          <span className="hint">{sent ? "Only an example. Nothing was sent." : <>Marked facts come from the note “Website prices”.</>}</span>
        </div>
      </div>
    </div>
  );
}
