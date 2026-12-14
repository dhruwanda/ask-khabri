# ask Khabri

[Open the web app](https://ask-khabri.vercel.app)

I have five minutes to read the news. Whatâ€™s changed since I last checked? Why should it matter to me as a citizen? And how do I know when Iâ€™m done?

I wanted there to be an end to the briefing. The last line is **â€œYouâ€™re caught up.â€** If I put my phone away feeling well informed and satisfied, Khabri has done its job. If Iâ€™m curious, I can still open the reporterâ€™s original piece.

I built this standalone prototype to show how a personal news agent could work within *The Indian Express* app. The mock newsroom archive has **25 articles across 11 developing stories**. All reporting and sources are fictional.

## Personal relevance along with editorial judgement

I might read three articles on the railways today because I have a train to catch tomorrow. How much does that tell you about the news Iâ€™d like to read six months from now?

**A reader should be able to explore a subject without accidentally training their future news feed.**

I choose my topics, reading time or story count, and language level â€” Plain, Standard or Professional. Editorial priority and recency decide the lead. For the remaining slots, matching three of my interests earns the same small boost as matching one. Where scores are close, Khabri makes room for stories from other desks.

Transport is a **topic**. A change in catering rules on a train is a **story**. The first report, an explainer and a correction are three **articles**. They get one place in the briefing. If I follow the story, a material change can earn it a place again.

## What would I ask before forming a view?

> The air quality in Nayanpur improved because the traffic restrictions worked.

**Did the index fall?** Yes, from 278 at noon on 5 December to 172 at noon on 8 December, both at Ring Road.

**What else changed?** The weather station recorded faster winds. Traffic restrictions remained in place.

**Can the city credit its restrictions for the fall?** The readings donâ€™t establish how much either factor contributed.

Personalisation should help determine what deserves a readerâ€™s attention. Even in a two-line summary in plain language, Iâ€™d want that last qualification to survive.

Each article has three questions to ask, with answers linked to the dated passages and sources behind them.

## What makes Khabri agentic?

â€œGive me five stories todayâ€ changes one briefing. â€œFrom now on, give me five storiesâ€ saves a standing instruction. Khabri interprets the request, picks the tools and can use one result to decide what to do next.

| Tool | What it does |
| --- | --- |
| `get_briefing` | Assembles a briefing within my reading budget. |
| `get_reader_profile` | Shows my preferences, follows and reading progress. |
| `update_preferences` | Saves changes I request, such as adding Transport. |
| `follow_story` | Follows or unfollows a story, asking which one if several fit. |
| `what_changed` | Finds updates and corrections since I last read a followed story. Seeing the headline leaves it unread. Opening the update marks it as read for me. |
| `search_archive` | Retrieves dated reports, passages and their sources. |
| `check_claim` | Checks pasted claims against the reporting and cites its evidence. |

Six tools are deterministic. **Claim checking is an AI-assisted workflow.** The model breaks down the claim, picks search terms and compares passages retrieved by PostgreSQL full-text search. If the evidence is thin, it can revise the terms and search once more.

A claim can be supported, contradicted, disputed or unresolved. Two articles quoting the same civic budget register still count as one source for those figures.

<details>
<summary>How a chat request works</summary>

The Next.js app sends the message to FastAPI. The backend identifies the reader from the session cookie. In the [LangChain loop](backend/news_agent.py), the model requests tools. Python validates and executes them for that reader and returns the results to the loop and the app.

Groq hosts the open-weight models. GPT-OSS 20B handles chat and keyword extraction. GPT-OSS 120B compares the evidence. A request gets up to four model calls. **Tools used** shows the tool sequence, call count and time taken.

The open article and up to five recent messages help resolve â€œthat storyâ€. Chat context expires after 30 minutes of inactivity. Signed-in readersâ€™ preferences and follows persist in PostgreSQL. Guest changes stay in the browser.

</details>

<details>
<summary>Inside the mock newsroom archive</summary>

I set up the `ie_mock` schema in PostgreSQL on Supabase. Each article is a short, three-paragraph piece. The summaries, questions and evidence links are prepared once and reused across readers. The [ranking code](backend/news_feed/ranking.py) uses fixed weights and estimates reading time from the headline and summary. Opening the standard briefing takes zero model calls.

| Tables | What they store |
| --- | --- |
| `stories`, `articles` | Events and their coverage, including updates, context, companion pieces and corrections. Event, publication and revision dates are separate. |
| `tags`, `story_tags`, `article_tags` | Subjects associated with each story and article. |
| `article_passages`, `sources` | Searchable passages, their sources and when each source became available. |
| `card_questions` | Questions, answers at each language level and links to supporting passages. |
| `readers`, `reader_tags`, `story_follows` | Briefing settings, interests, last visit and where each reader left off on each followed story. |
| `reader_credentials`, `reader_sessions` | Password hashes and sign-in sessions. |

</details>

## Where should the agent live?

The Indian Express could build its own agent or make selected tools available to a personal agent like Hermes through a Model Context Protocol (MCP) server.

I chose the **first-party approach** to keep the readerâ€™s relationship with the publication direct. The newsroom can present the reporting, evidence and corrections together. In production, an approved newsroom feed and the readerâ€™s subscription would govern access.

The other approach got me thinking. **If my personal agent can ask the newspaper for news, could the newspaperâ€™s agent also ask mine what Iâ€™d like to read?**

I see three levels of personalisation.

1. **Explicit, available today.** I choose my interests and can inspect and edit my standing instructions.
2. **Behavioural.** Reading patterns and feedback could refine the ranking. Iâ€™d want to know whether I felt better informed. Time spent in the app is a poor proxy for that.
3. **Cross-agent.** To help with a cold start, my assistant could suggest preferences when I sign up. Iâ€™d approve exactly what it shares.

Permission to retrieve reporting through MCP and permission to share reader preferences would be separate.

**WhatsApp is a work in progress.** Iâ€™d like to request my briefing, follow a story or forward a claim for checking right where I received it. The plan is to reuse the same tools with a separate WhatsApp profile. The web app saves a preferred briefing time. Scheduled delivery is still to come.

## Ideas I borrowed

Faye Dâ€™Souzaâ€™s Beatroot News got me thinking about what matters to a citizen. Julie Youngâ€™s *Brain Rot Bot* gave me the idea of a briefing I could finish. Kashish Kapoorâ€™s FinanceRadar helped me think about grouping articles around a developing event.

<details>
<summary>Running locally</summary>

A local copy needs a PostgreSQL database with the `ie_mock` archive, reader tables, views and functions. The database installers and sample data are maintained separately from this repository.

Copy [backend/.env.example](backend/.env.example) to `backend/.env.local` and fill in your database connection and model provider details. You can choose a model for each job and optionally adjust response length, timeout, temperature and reasoning effort. See [llm.py](backend/llm.py).

From `backend/`, with a Python virtual environment active, run

```sh
python -m pip install -r requirements.txt uvicorn python-dotenv
python -m uvicorn main:app --env-file .env.local --port 9010
```

In `frontend/.env.local`, set the local API URL used in [next.config.js](frontend/next.config.js) to `http://127.0.0.1:9010`. From `frontend/` in a second terminal, run

```sh
npm ci
npm run dev
```

Open [localhost:3000](http://localhost:3000).

</details>
