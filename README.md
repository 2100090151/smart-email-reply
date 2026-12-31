# ReplyDesk: smart email replies with approval

Users sign in with Google. The app reads their new unread emails from Gmail and Outlook, and a LangGraph agent drafts replies using facts from the user's own documents. Nothing is sent until the user presses **Approve and send**.

Architecture, data model, security and scaling: [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md)

## 1. Run the demo (no keys needed)

You need Python 3.12 or 3.13. The web app is already built, so Node.js is only needed to change it.

Windows (PowerShell):

```powershell
copy .env.example .env
cd backend
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

macOS or Linux:

```bash
cp .env.example .env
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000 and choose **Try the demo inbox**. The sample inbox never sends anything.

## 2. Connect an AI model

For low cost, use Claude Haiku 5.5. Create a key at [platform.claude.com](https://platform.claude.com), then in `.env` set `LLM_MODEL=anthropic:claude-haiku-5-5` and `ANTHROPIC_API_KEY`. Restart the app. The demo inbox now uses the real model, so you can judge its writing before connecting real mail.

For free testing, Gemini also has a free tier: set `LLM_MODEL=google_genai:gemini-3.5-flash-lite` and `GOOGLE_API_KEY`. Google may use free-tier text to improve its products and people may review it, so use it with test emails only, never real customer mail.

To control cost, set a monthly spend limit in the provider's console, and change `DAILY_DRAFTS_PER_USER` in `.env` if needed. Newsletters and automatic emails never reach the AI, so they cost nothing.

Once a model is set, the text of emails and matching passages goes to that provider. Say so in your privacy policy.

## 3. Google sign-in and Gmail

1. In [Google Cloud Console](https://console.cloud.google.com), create a project and enable the **Gmail API**.
2. Open **Google Auth Platform**. Set the app name and support email, and choose **External**.
3. Under **Data Access**, add `openid`, `email`, `profile`, `gmail.readonly` and `gmail.send`.
4. Under **Audience**, keep the status as **Testing** and add each Gmail address that will sign in as a test user.
5. Under **Clients**, create an OAuth client of type **Web application** with this redirect URI:
   `http://localhost:8000/auth/google/callback`
6. Copy the client ID and secret into `.env` and restart.

Limits to plan for:

- In Testing, only 100 listed users can sign in, and each must reconnect every 7 days.
- `gmail.readonly` is a restricted scope. A public launch needs Google's verification and, because this server handles the mail, a yearly third-party security assessment. Allow time and money for it.

## 4. Outlook

1. In [Microsoft Entra](https://entra.microsoft.com), open **App registrations** and create one. Allow accounts in any organisation and personal Microsoft accounts.
2. Add a **Web** redirect URI: `http://localhost:8000/auth/microsoft/callback`
3. Under **API permissions**, add the delegated Microsoft Graph permissions `User.Read`, `Mail.Read`, `Mail.Send` and `offline_access`.
4. Under **Certificates & secrets**, create a secret. Copy its **Value**, not its ID.
5. Put the client ID and secret in `.env` and restart. Sign in with Google, then choose **Settings > Add Outlook**.

Some companies require an administrator to approve the app first.

## 5. Publish for free

| Part | Free service |
|---|---|
| App | Render free web service |
| Database | Neon free Postgres |
| Keeping it awake | cron-job.org |

1. **GitHub:** put this folder in a **private** repository. `.env` is ignored by Git. Never upload it.
2. **Neon:** at [neon.com](https://neon.com), create a project in Singapore. Under **Connect**, turn **Connection pooling off** and copy the connection string. In the compute settings, set the maximum size to 0.25 CU.
3. **Render:** at [dashboard.render.com](https://dashboard.render.com), choose **New > Blueprint** and pick the repository. Check that the plan shown is **Free**. Fill in:
   - `DATABASE_URL`: the Neon string
   - `LLM_MODEL` and its key: see step 2. Leave them empty to publish with the simple demo writer
   - `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`: from step 3
   - Leave the others empty if you don't use them
4. **Google:** when the app is live, add `https://YOUR-ADDRESS.onrender.com/auth/google/callback` as a redirect URI. For Outlook, add `https://YOUR-ADDRESS.onrender.com/auth/microsoft/callback` in Microsoft.
5. **cron-job.org:** create a job that opens `https://YOUR-ADDRESS.onrender.com/health` every 10 minutes. Without it, the app sleeps after 15 minutes and stops checking email.
6. Open the address and sign in with a Gmail account from your Google test user list.

Limits of the free setup:

- New email is checked every 20 minutes. **Check for new email** checks at once.
- Render gives 750 free hours a month per workspace. One app running all month uses up to 744, so don't run a second free app in the same workspace.
- Render says free services aren't for production, and may restart or suspend them. Use this for testing, demos and a few users.
- `/health` doesn't use the database, so pings don't use up Neon's monthly hours.

**Paid, always on:** rename `render-paid.yaml` to `render.yaml` before creating the Blueprint. It includes its own database.

If you use your own domain, set `PUBLIC_URL` to it in Render and add its redirect URIs.

## 6. Or publish on your own server

1. In `.env`, set `DEMO_MODE=false`, your `https://` address as `PUBLIC_URL`, a long random `SECRET_KEY`, and `DB_PASSWORD`.
2. Add the `https://` redirect URIs in Google and Microsoft.
3. Run `docker compose up -d --build` behind an HTTPS proxy such as Caddy or Nginx.

## Develop

- Tests: `python -m pytest` inside `backend`
- Web app: `npm install`, then `npm run dev` inside `frontend`, with the server running on port 8000. Use the demo inbox there, because OAuth returns to port 8000.
- After changing the web app: `npm run build`

| Path | What it holds |
|---|---|
| `backend/app/agent.py` | The LangGraph agent |
| `backend/app/brain.py` | Prompts and model calls |
| `backend/app/rag.py` | Document splitting and search |
| `backend/app/mail.py` | Gmail, Outlook and demo mailboxes |
| `backend/app/oauth.py` | Sign-in and token refresh |
| `backend/app/service.py` | Syncing, processing, approvals |
| `backend/app/main.py` | API |
| `frontend/src` | React app |
done
