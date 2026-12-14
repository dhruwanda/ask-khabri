# ask Khabri

A personal news agent that builds a daily briefing readers can finish in the time they choose. The principal goal is for readers to leave feeling informed and being done for the day. To challenge and encourage curiosity, each news story comes with questions a reader should ask, including what changed, why it should matter and what the reporting supports. A prototype for *The Indian Express* uses **25 fictional articles across 11 developing stories**. [Live app](https://ask-khabri.vercel.app)

## Workflow

![...](ask-khabri.png)

After a successful user log-in, the Next.js app opens a Python-ranked briefing with zero model calls personalised to what is already known about the user. In chat, FastAPI identifies the reader from the session. A LangChain agent selects tools and uses their results to decide its next step. Python validates and executes each action. [Editable diagram](ask-khabri.drawio)

## What's built so far

- **Briefing selection.** `get_briefing` fits one article per story to a time or story limit. Editorial priority and recency set the lead. Topic matches receive a small boost, with room for other desks when scores are close.
- **Reader preferences.** `get_reader_profile` shows settings and follows. `update_preferences` saves explicit choices. “Five stories today” applies to one edition. “Five from now on” sets the default.
- **Story tracking.** `follow_story` tracks an event. `what_changed` finds material updates and corrections since the reader followed it or last opened an update. An unread update can earn a briefing slot.
- **Archive search.** `search_archive` retrieves dated passages and sources through PostgreSQL full-text search. Each article has Plain, Standard and Professional summaries and three questions with cited answers.
- **Claim verification.** `check_claim` extracts claims, compares passages and can search once more with revised terms. In Nayanpur, the Ring Road noon index fell from 278 on 5 December to 172 on 8 December. The effect of traffic restrictions remains unresolved.

Groq hosts the open-weight GPT-OSS models. The demo uses 20B for chat and keyword extraction and 120B to assess evidence. **Tools used** shows each chat request’s tool calls and latency.

## Mock newsroom archive

Supabase hosts the `ie_mock` PostgreSQL schema. Prepared summaries and answers are reused across readers.

| Tables | What they store |
| --- | --- |
| `stories`, `articles` | Developing events, coverage types, editorial priority and reporting dates |
| `tags`, `story_tags`, `article_tags` | Topics assigned to stories and articles |
| `sources`, `article_passages`, `card_questions` | Underlying sources, searchable passages, questions and cited answers |
| `readers`, `reader_tags`, `story_follows` | Settings, interests, follows and per-story reading progress |
| `reader_credentials`, `reader_sessions` | Password hashes and sign-in sessions |

## Run locally

1. Use a PostgreSQL database containing the mock archive and reader schema. The installers and seed data are maintained separately. Copy [backend/.env.example](backend/.env.example) to `backend/.env.local` and fill in your database and model provider details. Model and response length are configurable per task.
2. In `backend/`, with a Python virtual environment active, run

   ```sh
   python -m pip install -r requirements.txt uvicorn python-dotenv
   python -m uvicorn main:app --env-file .env.local --port 9010
   ```

3. In `frontend/.env.local`, point the [local API setting](frontend/next.config.js#L3) to `http://127.0.0.1:9010`. From `frontend/` in a second terminal, run the commands below and open [localhost:3000](http://localhost:3000).

   ```sh
   npm ci
   npm run dev
   ```

## Distribution and personalisation

The first-party app keeps editorial decisions and the reader relationship with the publisher. Personalisation is **explicit** today. Readers can explore a subject without changing their saved interests. **Behavioural personalisation** could use reading patterns and feedback. **Cross-agent personalisation** could let readers import selected preferences from their assistant with consent. A future Model Context Protocol (MCP) server could separately give that assistant access to publisher-approved reporting.

**WhatsApp is in progress.** The planned private chat uses the same tools with a separate reader profile for briefings, story follows and checks on forwarded claims. Scheduled delivery comes later.
