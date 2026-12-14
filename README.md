# ask Khabri

A finite reader briefing and conversational agent over the fictional Indian Express demo archive. The Next.js app and FastAPI service use the existing `ie_mock` schema. The standard briefing, Profile, Following and passage views work with zero model calls.

## Use Groq on the deployed app

For a Vercel-only demo, configure the backend in the Vercel project. You can skip every local command and leave `.env.example` as supplied. You do not need a `.env.local` file. If the hosted app already saves profiles and follows, reuse its database connection.

1. Open [GroqCloud API Keys](https://console.groq.com/keys) and sign in or create an account. Use the Free plan. If you already created a key, use it. Otherwise select **Create API Key** and copy the generated key into a password manager. The key works whether or not the screen offers a name field.
2. Open your **ask-khabri** project in Vercel. Under **Settings → Environment Variables**, add each model setting below for **Production**. If you want to try a preview deployment first, select **Preview** too. Keep the key private on the backend.
3. Keep the database settings used by the current working feed. If needed, check the two connection options below.
4. Deploy the updated source through the project's connected repository. If that version is already deployed, redeploy it after changing the environment variables. A settings change applies to a new deployment. Readers can then use the Vercel URL from their browsers.
5. Sign in and try **Give me five stories today**. Expand **Tools used** and look for `get_briefing`. Groq's free plan has usage limits. If you hit one, wait for it to reset. [Groq limits](https://console.groq.com/docs/rate-limits)

| Vercel variable | Example value | What it does |
| --- | --- | --- |
| `KHABRI_LLM_BASE_URL` | `https://api.groq.com/openai/v1` | Sends model requests to Groq. |
| `KHABRI_LLM_API_KEY` | Your private Groq key | Authorises requests for all three jobs. |
| `KHABRI_CHAT_MODEL` | `openai/gpt-oss-20b` | Understands the reader's message and chooses tools. |
| `KHABRI_KEYWORD_EXTRACTION_MODEL` | `openai/gpt-oss-20b` | Separates a claim into checkable statements and picks archive search terms such as “Ring Road” and “traffic restrictions”. |
| `KHABRI_REASONING_MODEL` | `openai/gpt-oss-120b` | Compares those statements with dated passages, can request one more search, and explains what the reporting supports. |

LangChain's `ChatOpenAI` adapter speaks the API format supported by Groq. With these settings Groq receives the requests. The `openai/` prefix in these Groq model IDs identifies the model family. To switch to an OpenAI-compatible OmniRoute gateway, change the endpoint, key and model identifiers in Vercel.

### Connect Vercel to Supabase

In the Supabase project, **Connect** shows the PostgreSQL pooler URI. Choose either connection format below. The password belongs to the database user.

- If your URI contains `[YOUR-PASSWORD]` or `[YOUR-DATABASE-PASSWORD]`, use it as `SUPABASE_POOLER_URI` and save the actual password as `SUPABASE_DB_PASSWORD` in Vercel. The backend inserts and encodes the password when it connects.
- If you already have a complete connection string, save it as `DATABASE_URL`. Include the URL-encoded password in that string. A populated `DATABASE_URL` takes precedence.

The deployed backend reads its own Vercel environment. A secret stored only in Supabase does not populate Vercel. The hosted app can reuse existing working Vercel settings. Keep secrets out of Git, chat and frontend variables.

### Optional model settings

The demo supplies defaults. For later tuning, `MAX_TOKENS` caps the response length, `TIMEOUT` sets the number of seconds to wait, `TEMPERATURE` controls how much the output varies and `REASONING_EFFORT` requests a level of reasoning on models that support it. Prefix any of these with the job, for example `KHABRI_REASONING_TIMEOUT=30`. A temperature of `omit` uses the provider's default. `KHABRI_MODEL` can supply a shared model when you leave a job's model unspecified. Existing installations can continue using the older `KHABRI_EXTRACT_` and `KHABRI_VERIFY_` settings.

## The six tools

| Tool | Operation |
| --- | --- |
| `get_briefing` | Apply settings for this briefing only, then run the existing feed and ranking functions. |
| `update_preferences` | Merge explicitly requested changes with the reader's current settings. The Profile form and chat share the writer. |
| `follow_story` | Follow or unfollow a resolved story. Repeating a follow preserves its cutoff. |
| `what_changed` | Retrieve published updates and corrections after the per-story cutoff or a supplied date. Also available from Following. Opening a material report advances the cutoff to its publication time. |
| `search_archive` | Search short article metadata and indexed passages. Return dated articles and citations with underlying sources. A historical query filters article, revision and source availability before limiting results. |
| `check_claim` | Extract up to three propositions, search the archive, compare passages and optionally try a second query. Each finding identifies what was said, what the evidence establishes and the distinct cited sources. The claim form calls this workflow directly. |

`backend/news_agent.py` binds the six typed tool schemas using LangChain. For signed-in readers the backend resolves identity from the session cookie. Recent conversation uses a short, signed continuation tied to that session. Guest settings and follows are returned to the browser for local storage. Pasted claims and retrieved passages enter the checker as data. Each turn allows up to four model calls in total, including the checker, and up to eight tool calls. The UI's **Tools used** disclosure and backend logs show counts and latency. The small per-process cache can reuse extraction and comparison when the session, model settings, claim and evidence inputs match.

### Where a signed-in chat request goes

The browser sends the message to `POST /api/chat` with its session cookie. FastAPI on Vercel looks up that session in Supabase and loads the reader's saved settings and follows. LangChain sends the message and relevant context to the configured model on Groq. Groq can request a tool. Python executes it for the reader identified by the session. FastAPI returns the reply and results to the browser. Supabase keeps durable settings and read progress. A short signed chat history tied to the session helps resolve references such as “that story.”

The six tools are registered together in `backend/news_agent.py`. Three live in `reader_actions.py` (briefing, preferences, follow), two in `news_search.py` (archive search, what changed), and one in `check_claim.py` (claim checking).

## Try the demo

1. Save a three-story edition. Ask **Give me five stories today** and open the normal briefing again.
2. Ask **From now on, give me five stories, add Transport, and follow the Nayanpur air-quality story.** Check Profile and Following, then sign out and back in.
3. While signed in, follow via chat or the Follow button. After following the story, run `demo/publish_air_update.sql` once in a private demo copy of the archive. The script publishes a low-priority fictional monitoring notice at the current time. Open the next briefing and **What changed?** in Following. Seeing the headline in the feed leaves the update unread. Open the notice, go back and ask **What changed since I last read the Nayanpur air-quality story?** With no later material update or correction, Khabri reports that you are caught up. You can publish before the meeting if you follow first and leave the update unopened. Rerunning the SQL skips the existing notice.
4. In **Check a claim**, paste **The Ring Road index fell because traffic restrictions worked.** The reporting supports the observed fall. The cause remains unresolved. The mock ward funding register provides a second example where two articles share one source.
5. For a date-sensitive check, ask **Is catering compulsory on a new Riverline R10 booking on 11 December?** The revised circular applies to new bookings from 10 December.

For the web integration tests, point `KHABRI_TEST_DATABASE_URL` at a disposable PostgreSQL database loaded with both mock installers. The suite creates temporary readers and an update there. The model responses come from a loopback test server that exercises the real LangChain HTTP adapter. From `backend/` run

```sh
python -m pip install httpx
python -m unittest discover -s tests -v
```

The saved briefing time is a preference. The current demo checks pasted text and supports excerpts or transcripts from screenshots and social posts.


<details>
<summary>Developer reference for running on your own computer</summary>

## Optional local development

For development on your own computer, copy `backend/.env.example` to `backend/.env.local`. Preserve any existing settings. The first command below installs Python dependencies, including Uvicorn (the backend server) and python-dotenv (the local settings loader). The second starts the backend. A second terminal runs the frontend alongside it. Vercel runs both services for the hosted demo.

Use the existing mock archive and reader accounts installer from the [project handoff](https://chatgpt.com/space/page_474aa1ac56188191a318acf3b48bbdd4). This update requires the archive views, passage search function and account columns already supplied there.

From `backend/`, use a Python virtual environment and run

```sh
python -m pip install -r requirements.txt uvicorn python-dotenv
python -m uvicorn main:app --env-file .env.local --port 9010
```

From `frontend/`, set `KHABRI_LOCAL_API_URL=http://127.0.0.1:9010` in `.env.local`, then run

```sh
npm ci
npm run dev
```

</details>
