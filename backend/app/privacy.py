"""The public privacy page. It names the AI provider that is really configured, so it can't drift from the app."""
from html import escape

from .config import settings

PROVIDERS = {"anthropic": "Anthropic (Claude)", "openai": "OpenAI", "google_genai": "Google (Gemini API)"}

STYLE = """body{margin:0;background:#e9eef2;color:#17222f;font:17px/1.6 system-ui,sans-serif}main{max-width:680px;margin:0 auto;padding:48px 20px 80px}
h1{font-size:2rem;line-height:1.2;margin:.5rem 0 .25rem}h2{font-size:1.15rem;margin:2.2rem 0 .4rem}p{margin:.5rem 0}li{margin:.35rem 0}a{color:#1d4c9e}.date{color:#55626f}"""


def page() -> str:
    names = list(dict.fromkeys(PROVIDERS.get(m.split(":")[0], m.split(":")[0])
                               for m in (settings.llm_model, settings.embedding_model) if m))
    training = "and not used to train AI models"
    if names and settings.ai_only_for.strip():
        training = "and, apart from the accounts described under AI processing, not used to train AI models"
        ai = (f"<p><strong>For most accounts, no AI provider is used.</strong> Drafts are written with simple rules inside the app, and your emails and "
              f"documents are not sent to any AI provider. If your account uses this, the app says so after you sign in.</p>"
              f"<p>A few accounts belonging to the app's owner are used to try AI drafts. For those only, the email's sender, subject and text, with matching "
              f"passages from the owner's documents, go to {escape(' and '.join(names))}. This may be a free service, where the provider can use the text to "
              f"improve its products and its reviewers may read it.</p>")
    elif names:
        ai = (f"<p>To write a draft, the app sends the email's sender, subject and text, together with matching passages from your documents "
              f"and your name, tone and signature, to {escape(' and '.join(names))}. Your sign-in details are never sent.</p>")
    else:
        ai = "<p>Drafts are written with simple rules inside the app. Your emails are not sent to any AI provider.</p>"
    contact = escape(settings.contact_email)
    contact_html = f'<h2>Contact</h2><p>Questions about your data: <a href="mailto:{contact}">{contact}</a></p>' if contact else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Privacy policy - ReplyDesk</title><style>{STYLE}</style></head><body><main>
<a href="/">ReplyDesk</a><h1>Privacy policy</h1><p class="date">Last updated 22 December 2026</p>
<p>ReplyDesk drafts replies to your emails using your own documents. It sends a reply only when you approve it.</p>
<h2>What the app reads and stores</h2><ul>
<li>Your name and email address, from Google when you sign in.</li>
<li>New unread emails in your inbox from the last {settings.lookback_days} days, and later ones while your mailbox is connected: sender, subject, text and date. Attachments are not read.</li>
<li>The drafts and replies made in the app, and the documents and notes you add.</li>
<li>The access Google or Microsoft gives the app to your mailbox. It is stored encrypted. The app never sees your password.</li></ul>
<h2>What it is used for</h2><p>Only for the features you see: deciding which emails need an answer, drafting replies, and sending the ones you approve.
Your data is not sold, not used for advertising, {training}.</p>
<h2>AI processing</h2>{ai}
<h2>Who else handles the data</h2><p>The app runs on Render and stores its data in a Neon database, both in Singapore. The people who run the app don't read your emails, unless you ask for help with one, or it is needed for security or by law.</p>
<h2>Google user data</h2><p>ReplyDesk's use and transfer of information received from Google APIs to any other app will adhere to the
<a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data Policy</a>, including the Limited Use requirements.</p>
<h2>Keeping and deleting data</h2><p>Data is kept until you delete it. In Settings, disconnecting a mailbox deletes its emails and drafts, and deleting your account deletes everything.
You can also remove the app in your <a href="https://myaccount.google.com/connections">Google account</a> at any time.</p>
{contact_html}</main></body></html>"""
