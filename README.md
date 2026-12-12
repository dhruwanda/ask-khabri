# ask Khabri

A finite reader briefing and conversational agent over the fictional Indian Express demo archive. The Next.js app and FastAPI service use the existing `ie_mock` schema. The standard briefing, Profile, Following and passage views work with zero model calls.

## Configure the model endpoint

All provider calls go through `backend/llm.py`. Copy `backend/.env.example` to `backend/.env.local` for local use, or set the same variables on the Vercel backend. Keep credentials server-side.

| Setting | Value |
| --- | --- |
| `KHABRI_LLM_BASE_URL` | Your gateway's OpenAI-compatible base URL, including its version path. The adapter uses `chat/completions` and structured function calling. |
| `KHABRI_LLM_API_KEY` | The credential accepted by that endpoint. |
| `KHABRI_CHAT_MODEL` | A tool-capable model for interpreting messages and choosing reader actions. |
| `KHABRI_EXTRACT_MODEL` | A smaller model for identifying propositions, entities and search terms. |
| `KHABRI_VERIFY_MODEL` | A model for comparing evidence, deciding whether another search could help, and giving qualified findings. |
| `KHABRI_MODEL` | Optional fallback model for any unspecified purpose. |

Use OmniRoute model aliases when connecting that gateway. The `PURPOSES` table in `llm.py` contains the generation defaults. Each purpose also accepts `MAX_TOKENS`, `TEMPERATURE`, `TIMEOUT` and optional `REASONING_EFFORT` overrides with its own environment prefix. Set temperature to `omit` when the endpoint requires that. The backend leaves the provider URL and model names unset until configured.

## Local development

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

## The six tools

| Tool | Operation |
| --- | --- |
| `get_briefing` | Apply one-off overrides, then run the existing feed and ranking functions. |
| `update_preferences` | Merge explicitly requested changes with the reader's current settings. The Profile form and chat share the writer. |
| `follow_story` | Follow or unfollow a resolved story. Repeating a follow preserves its cutoff. |
| `what_changed` | Retrieve published updates and corrections after the per-story cutoff or a supplied date. Also available from Following. Opening a material report advances the cutoff to its publication time. |
| `search_archive` | Search short article metadata and indexed passages. Return dated articles and citations with underlying sources. A historical query filters article, revision and source availability before limiting results. |
| `check_claim` | Extract up to three propositions, search the archive, compare passages and optionally try a second query. Each finding identifies what was said, what the evidence establishes and the distinct cited sources. The claim form calls this workflow directly. |

`backend/news_agent.py` binds the six typed tool schemas using LangChain. For signed-in readers the backend resolves identity from the session cookie. Recent conversation uses a short, signed continuation tied to that session. Guest settings and follows are returned to the browser for local storage. Pasted claims and retrieved passages enter the checker as data. Each turn allows up to four model calls in total, including the checker, and up to eight tool calls. The UI's **Tools used** disclosure and backend logs show counts and latency. The small per-process cache can reuse extraction and comparison when the session, model settings, claim and evidence inputs match.

## Try the demo

1. Save a three-story edition. Ask **Give me five stories today** and open the normal briefing again.
2. Ask **From now on, give me five stories, add Transport, and follow the Nayanpur air-quality story.** Check Profile and Following, then sign out and back in.
3. After following the story, run `demo/publish_air_update.sql` once in a private demo copy of the archive. The script publishes a low-priority fictional monitoring notice at the current time. Open the next briefing and **What changed?** in Following. Open the notice's supporting passage and revisit **What changed?** to see the updated reading state.
4. In **Check a claim**, paste **The Ring Road index fell because traffic restrictions worked.** The reporting supports the observed fall. The cause remains unresolved. The mock ward funding register provides a second example where two articles share one source.
5. For a date-sensitive check, ask **Is catering compulsory on a new Riverline R10 booking on 11 December?** The revised circular applies to new bookings from 10 December.

For the web integration tests, point `KHABRI_TEST_DATABASE_URL` at a disposable PostgreSQL database loaded with both mock installers. The suite creates temporary readers and an update there. The model responses come from a loopback test server that exercises the real LangChain HTTP adapter. From `backend/` run

```sh
python -m pip install httpx
python -m unittest discover -s tests -v
```

The saved briefing time is a preference. The current demo checks pasted text and supports excerpts or transcripts from screenshots and social posts.

