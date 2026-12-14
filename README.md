# ask Khabri

A personal news agent that helps readers stay informed, follow developments, verify claims and ask better questions — without turning news consumption into an endless feed.

[Live web prototype](https://ask-khabri.vercel.app) · Independent proof of concept for a news publisher, conceived with *The Indian Express* as the reference use case.

## Why build a news agent?

As AI assistants increasingly become a way for people to discover and consume news, there is an opportunity for publishers to rethink the experience of reading news itself, rather than merely introduce another way to summarise an article.

There is more news in a day than most people can keep up with. Yet a shorter summary alone does not necessarily leave someone better informed. A headline might report that pollution fell after traffic restrictions were introduced, while leaving unanswered how much of that improvement can actually be attributed to the restrictions. The most valuable part of journalism is often the question the reporter thought to ask, rather than the headline alone.

Khabri explores four broad objectives:

- **Make news consumption finite.** Let readers choose how much time they want to spend or how many stories they want to read, and leave with a sense of being informed and done for the day.
- **Personalise without creating an echo chamber.** Give readers control over their interests, followed stories and reading preferences while retaining important public-interest reporting and exposure to other subjects.
- **Encourage curiosity and critical thinking.** Help readers understand what changed, why it matters, what the available evidence supports and what questions remain unanswered.
- **Make credible reporting useful beyond the news app.** Let readers investigate claims they encounter elsewhere and explore delivery through channels they already use, such as WhatsApp.

> Personalisation should help determine what deserves the reader's attention, not determine what version of reality the reader receives.

The objective is not to maximise time spent in the app, but to make the time spent reading news meaningful.

## Two approaches to agentic news delivery

There are two ways a publisher could participate in an ecosystem of personal AI agents. Both can provide personalised news; the distinction is where the reader interacts with the agent and who controls that experience.

| | 1. Publisher-owned news agent | 2. Enable readers' personal agents |
| --- | --- | --- |
| Experience | An agent embedded in the publisher's website or app | Readers use ChatGPT, Claude, Hermes or another personal assistant |
| Personalisation | Publisher-managed reader profile and standing instructions | Potentially richer context from an assistant that already knows the reader |
| Reader relationship | Direct; the publisher owns the experience | Mediated by another application, which may become the reader's primary destination |
| Editorial control | Greater control over presentation, evidence and recommendations | Control over the material exposed, but less control over its subsequent presentation |
| Business implications | Retains a direct opportunity for subscription, advertising and engagement | New distribution and subscription opportunities, but potential loss of visits, brand visibility and direct reader insight |
| Engineering | Dedicated agent, application backend and reader accounts | Approved tools and content exposed through a secure API or MCP server |

### Why I chose the first approach

For this prototype, I wanted to focus on the reader experience and the actual capabilities a news agent should possess. A first-party product allows me to demonstrate how a reader configures the agent, how it remembers instructions, how news is selected, how an assertion is investigated and how the system handles uncertainty. It also makes the publisher's editorial principles a part of the experience, rather than leaving the final presentation entirely to an external assistant.

The second approach is a compelling distribution opportunity. A publisher could offer selected capabilities through a remote Model Context Protocol (MCP) server, allowing a reader's own agent to retrieve a briefing, search approved passages or follow a story. Someone who already uses a personal assistant might benefit from its broader knowledge of their preferences, without needing to start from scratch in a news app.

However, external access raises questions that go beyond building an MCP server: authentication, subscriber entitlements, permitted content reuse, rate limits, extraction through repeated requests and the possibility that an external agent stores, reproduces or misrepresents reporting. A publisher may permit retrieving a small set of evidence passages without permitting an entire archive download.

MCP SDKs standardise the tool interface; the more consequential decisions are which resources and operations to expose, under what permissions, and how to integrate with the publisher's existing content management and subscription systems. I do not have access to that infrastructure, and building an external connector would not resolve these product and commercial questions. I therefore chose to build the first-party experience first, with reusable backend capabilities that could be exposed to external agents later.

## What makes Khabri agentic?

The agent is not simply a conversational interface over an archive. It can interpret an instruction, select an appropriate tool, use the result to determine its next action, and persist a decision that changes the reader's future experience.

For example, a reader could ask:

> Give me five stories today. From tomorrow, keep my briefing to ten minutes, and follow the Nayanpur air-quality story.

The agent must distinguish a temporary request from a standing instruction, locate the intended developing story, save the appropriate settings and assemble an edition. If the story is ambiguous, it should clarify rather than follow an arbitrary match. When the reader returns, the saved preferences and follow are available without having to repeat the instructions.

The implementation uses a bounded tool-calling loop built with LangChain components. The LLM interprets requests and proposes actions; Python validates arguments, executes the operations and returns structured results. The model does not receive arbitrary database access or choose the identity of the reader.

| Tool | Capability |
| --- | --- |
| `get_reader_profile` | Inspect the current reader's saved preferences, follows and reading progress |
| `get_briefing` | Assemble an edition using saved settings or a one-off reading budget |
| `update_preferences` | Persist explicitly requested standing instructions |
| `search_archive` | Retrieve reporting, dated evidence and prepared language variants |
| `follow_story` | Follow or unfollow a resolved developing story |
| `what_changed` | Retrieve substantive updates and corrections since a specified or saved checkpoint |
| `check_claim` | Extract checkable propositions, retrieve evidence, assess and refine the search if necessary |

These seven tools implement the six original product capabilities: personalisation, story ranking, story tracking, news retrieval, simplification and claim verification. Simplification is handled through prepared reading-level variants rather than a separate generation tool.

Not every operation needs an agent. The first six tools execute defined backend operations, whereas claim verification involves a bounded AI-assisted investigation. The conversational agent can compose these capabilities. Proactive delivery is a further extension of this design: the reader's delivery-time preference can be saved today, but scheduled outbound delivery is not yet implemented.

## Product and design choices

### 1. Personalisation with memory, not overcorrection

Three levels of personalisation were considered:

| Level | Approach | Status |
| --- | --- | --- |
| Explicit | Reader chooses interests, reading duration or story count, language complexity, delivery time and followed stories | Implemented |
| Behavioural | Learn from reading patterns, saved articles and explicit feedback | Future exploration |
| Cross-agent | Import relevant, reader-approved preferences from an existing personal assistant to reduce the cold-start problem | Proposed |

A question about a topic does not automatically become a preference. A reader should be able to explore a subject without accidentally training their future news feed. Topic interests and follows of individual developing stories are separate concepts.

Signed-in readers have persistent settings, follows and reading checkpoints in PostgreSQL. Short-term conversational context is separate: the chat retains up to five recent reader/assistant messages and uses signed context with a 30-minute validity window. An external assistant's memory is not required.

Cross-agent personalisation could also work in the opposite direction to news distribution: instead of merely letting a personal assistant consume a publisher's news, the publisher could receive a small preference profile that the reader chooses to share. MCP does not grant access to an assistant's complete memory; it could carry selected context as tool parameters. There is no need to import raw chat histories or infer sensitive beliefs.

### 2. Ranking news for importance, relevance and a finite reading budget

The ranking engine is deliberately rule-based at this stage. Editorial priority and freshness establish the lead; personal interest provides a bounded adjustment rather than determining the entire edition.

The current Python implementation considers up to 50 recent, available cards. It starts with editorial priority (1–5), adds a non-cumulative recency bonus of 2, 1 or 0.5 points for articles published within one, three or seven days respectively, adds 0.5 for an article new since the reader's last visit and at most 1 for a matching interest.

The lead is selected on editorial priority and recency alone, among eligible cards. The briefing selects one card per developing story, makes room for a meaningful unread update to a followed story when possible, and introduces variety among similarly ranked cards. It fits the resulting selection to the reader's time or story-count limit. Discover can contain multiple articles from a story, spaced apart where possible.

Different kinds of news have different useful lives. An election result can lose urgency rapidly while an investigation remains valuable for longer. The current recency rule is a simple baseline; story-specific decay and revised importance after new developments are opportunities for refinement.

With sufficient feedback, a statistical ranking model (for example, logistic regression predicting a defined meaningful-reading outcome) could learn the relative contribution of these signals. Time spent reading could be one input, but it is an imperfect proxy for understanding. I would not optimise solely for clicks or dwell time: the goal is a reader who is well informed and satisfied, with editorial and diversity safeguards retained independently of the learned score.

### 3. Follow a story, not every article about it

A story is an evolving event; an article is one piece of coverage of that event. Multiple reports can describe the same development, explain its background, or report genuinely new information.

Khabri records follows and per-reader checkpoints, distinguishes substantive updates and corrections from contextual coverage, and can answer what changed since the reader last checked. Merely seeing a headline is not equivalent to reading the update. Opening an update advances the relevant reading checkpoint. The aim is to earn the reader's attention with a genuine development, not repeatedly notify them about the same event.

### 4. Simplification and questions that encourage inquiry

The archive contains prepared Plain, Standard and Professional summaries and three questions with evidence-linked answers for each article. Readers can move between language levels without changing the underlying facts, figures, dates, attribution or uncertainty. Reading difficulty and the amount of news are separate preferences.

The questions on a card are intended to go beyond a headline: what happened, what the evidence establishes, and what remains worth investigating. A reader can inspect supporting passages or open the complete mock article rather than rely entirely on a condensed card.

### 5. Claim verification as an evidence investigation

The fact-checker accepts pasted text and identifies up to three checkable propositions. It separates the kind of claim (for example, a measurement, allegation or inference) from the verdict on the available evidence: **supported, contradicted, disputed or unresolved**.

The workflow extracts precise search terms, retrieves dated passages using PostgreSQL full-text search, and asks a reasoning model to compare the claim with that evidence. If the evidence is weak, the model can request one additional search using revised terms, subject to the request budget. Returned citations are validated against retrieved passages. The underlying source is identified so that repeated references to the same source are not mistaken for independent corroboration.

A claim may concern an event on one date while the evidence becomes available on another. The retrieval layer supports an as-of cutoff and takes publication, source and revision dates into account. A subsequent correction can change the current assessment without making earlier information retrospectively available.

**Example from the fictional archive:** the Ring Road air-quality index in Nayanpur fell from 278 at noon on 5 December to 172 at noon on 8 December. The archive also records faster winds. The measured improvement is supported; the assertion that traffic restrictions caused that improvement remains unresolved. The system should be able to find several relevant reports and still acknowledge that they do not establish causality.

This is a check against the supplied archive, not an unrestricted fact-check of the internet. Screenshots, automatic link extraction and semantic/vector retrieval remain potential extensions. The current search is indexed full-text retrieval, not vector search.

## Architecture

The news-specific intelligence sits in shared application functions, not entirely in a model prompt or a general-purpose agent. This makes editorial rules, permissions and news operations consistent across interfaces and model providers, while improving auditability and avoiding unnecessary model calls.

```mermaid
flowchart TB
    Web[Next.js web application] --> API[FastAPI backend]
    WA[WhatsApp private trial] -. Twilio webhook .-> API
    API --> Direct[Direct application operations]
    API --> Agent[LangChain tool-calling loop]
    Agent <--> Models[Groq / configurable model endpoint]
    Agent --> Core[Shared Python news functions]
    Direct --> Core
    Core --> Rank[Ranking and briefing]
    Core --> Reader[Preferences and story tracking]
    Core --> Evidence[Archive search and claim verification]
    Rank --> DB[(Supabase PostgreSQL)]
    Reader --> DB
    Evidence --> DB
    Evidence <--> Models
```

- **Next.js / Vercel:** publisher-style reader interface, profiles, briefings, article cards and chat.
- **FastAPI / Python:** session resolution, validated API operations, news functions and agent orchestration.
- **PostgreSQL / Supabase:** relational content archive, evidence, reader profiles and persistent instructions. The backend uses SQL directly; it does not require Supabase's generated Data API.
- **LangChain:** a controllable tool-calling environment for the dedicated news agent. A general-purpose harness such as Hermes could be an external client in a future integration, but is not required for this product.
- **Groq:** hosts GPT-OSS 20B for chat and keyword extraction and GPT-OSS 120B for evidence reasoning in the current demo. The model endpoint and task-specific models are configurable through environment variables.

A normal briefing load requires **zero LLM calls**. Prepared cards and answers are reused across readers; ranking and profile changes are implemented in code. Chat and evidence investigation use models where interpretation is needed. The current request budget is four model calls and eight tool calls, including nested verification work. Structured model outputs have a short-lived cache scoped to the request identity and input, including the evidence and model configuration. Tool traces expose the operations performed, model usage and latency for inspection.

Implementation: [agent loop](backend/news_agent.py) · [ranking](backend/news_feed/ranking.py) · [archive retrieval](backend/news_search.py) · [claim verification](backend/check_claim.py) · [model configuration and budgets](backend/llm.py) · [API](backend/main.py).

## Mock newsroom archive

The prototype uses **25 fictional articles across 11 developing stories** covering a range of subjects, with reporting dates, differing urgency, material updates, contextual pieces and underlying sources. This makes it possible to exercise prioritisation, story deduplication, language variants, temporal retrieval and evidence comparison without needing access to a publisher's internal systems or reproducing its reporting.

All articles, source passages and findings in the demo are fictional. This is not a live Indian Express feed or a claim to have verified real-world news. In production, the archive would be populated from an authorised publisher feed or export, including revisions, corrections and applicable access rights. The CMS (the software used to create, edit and publish articles) and the historical content archive need not be separate systems; the integration depends on the publisher's actual infrastructure.

The `ie_mock` PostgreSQL schema includes:

| Tables | Responsibility |
| --- | --- |
| `stories`, `articles` | Developing events, coverage roles, editorial priorities and reporting dates |
| `tags`, `story_tags`, `article_tags` | Topic associations |
| `sources`, `article_passages`, `card_questions` | Evidence provenance, searchable text and questions with cited answers |
| `readers`, `reader_tags`, `story_follows` | Reader settings, interests, followed stories and reading checkpoints |
| `reader_credentials`, `reader_sessions` | Account credentials (hashed passwords) and sessions |

## WhatsApp as a second distribution channel

A reader often encounters a dubious claim on WhatsApp itself. Asking them to switch applications, copy a claim and initiate a new conversation creates unnecessary friction. A dedicated publisher-owned chat could let the reader forward a message directly for checking, request a briefing, follow stories or change preferences.

This is not a second agent: it reuses the same Python capabilities and archive, with a channel-specific reader profile. The repository includes a [Twilio webhook adapter](backend/whatsapp.py) for incoming text, including forwarded text, with sender validation and message deduplication. The private trial's preview mode processes and records responses but does not deliver normal replies through WhatsApp; a compatible sender and messaging configuration are still needed for end-to-end delivery. Screenshots, scheduled morning briefings, notifications, and real publisher-account/subscription linking are outside the current working demo.

## Evaluation and next steps

The product should be judged on whether it helps readers become informed, not simply whether its model answers fluently. Useful evaluation cases include:

| Area | What to test |
| --- | --- |
| Briefing | Budget adherence, public-interest coverage, diversity and duplicate-story avoidance; reader-reported sense of completion |
| Memory | Explicit standing instructions persist; one-off requests and exploratory questions do not alter future preferences |
| Tracking | Unread material developments surface; contextual reports do not create unnecessary alerts |
| Verification | Citation entailment, attribution, temporal validity, treatment of causal claims and appropriate abstention |
| Simplification | Numbers, dates, meaning and qualifications remain consistent across language levels |
| Efficiency | Model calls, latency, token usage and successful task completion |

The next priorities are end-to-end WhatsApp delivery, scheduled briefings, broader evaluation and integration with an authorised newsroom archive. Behavioural and cross-agent personalisation and MCP distribution remain possible future extensions, rather than requirements for the current prototype.

## Run locally

A PostgreSQL database populated with the mock archive and reader schema is required. Database installers and seed data are maintained separately; cloning the repository alone does not provision the dataset.

1. Copy [`backend/.env.example`](backend/.env.example) to `backend/.env.local`. Configure the database connection and the model provider credentials. Keep secrets outside version control.
2. From `backend/`, with a Python virtual environment active:

   ```sh
   python -m pip install -r requirements.txt uvicorn python-dotenv
   python -m uvicorn main:app --env-file .env.local --port 9010
   ```

3. Configure `frontend/.env.local` using the [local API setting](frontend/next.config.js#L3) to point to `http://127.0.0.1:9010`. From `frontend/`:

   ```sh
   npm ci
   npm run dev
   ```

   Open [localhost:3000](http://localhost:3000).

## Design influences

- [Julie Young's Brain Rot Bot (INMA)](https://web.inma.org/blogs/young-audiences-initiative/post.cfm/in-the-age-of-agents-a-young-subscriber-built-her-own-news-bot) — a finite, reader-configured briefing and the implications of agent-mediated access to journalism.
- [Faye D'Souza on news selection](https://www.onmanorama.com/news/business/2026/02/26/faye-dsouza-digital-journalist-techspectations.html) — citizen relevance, context and editorial judgement rather than attention capture.
- [FinanceRadar](https://financeradar.news/about) — grouping repetitive coverage into developing events and ranking material updates.
