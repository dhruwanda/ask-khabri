# ask Khabri

A personal news agent that helps readers stay informed, follow developments, verify claims and ask better questions, without turning news into an endless feed.

[Live web prototype](https://ask-khabri.vercel.app) · Independent POC, with *The Indian Express* as the reference use case.

## Why build a news agent?

As AI assistants change how people discover and consume news, publishers have an opportunity to rethink the reading experience rather than simply introduce another way to summarise articles. A headline might report that pollution fell after traffic restrictions were introduced, without establishing how much of that improvement can be attributed to the restrictions. Often, the most valuable part of journalism is the question the reporter thought to ask.

Khabri explores four broad objectives:

- **Finite news consumption:** let readers choose a time or story limit and leave feeling informed and done for the day.
- **Balanced personalisation:** accommodate individual interests without excluding important public-interest reporting or reinforcing their existing biases.
- **Curiosity and critical thinking:** help readers understand what changed, what the evidence establishes and what questions remain unanswered before they form a view.
- **Accessible, credible journalism:** adapt language complexity, preserve factual nuance and let readers investigate claims they find beyond the news app.

## Two approaches to agentic news delivery

**1. Build a publisher-owned news agent.** A personalised agent within the publisher's app keeps the reader relationship, editorial judgement and experience with the publisher. I chose this approach to explore what a news agent should actually do, how readers configure it and how it can serve them consistently.

**2. Enable readers' existing personal agents.** A publisher could expose selected capabilities through MCP, allowing ChatGPT, Claude or Hermes to retrieve briefings, search reporting or follow stories. This offers wider distribution and potentially richer reader context, but gives the publisher less control over presentation and the direct reader relationship. SDKs simplify MCP implementation; the more consequential choices concern content permissions, subscriber entitlements, security, usage limits and what resources to expose. Without access to the publisher's actual content and subscription infrastructure, I chose to defer this integration and keep the underlying news functions reusable.

## What makes Khabri agentic?

Beyond answering questions, the agent can interpret instructions, select tools, reason over their results and take actions that change the reader's future experience.

> Give me five stories today. From tomorrow, keep my briefing to ten minutes, and follow the SpiceJet story.

The agent distinguishes a one-off request from a standing instruction, resolves the story, updates the reader's preferences and assembles a briefing. It can ask for clarification if the intended story is ambiguous. Saved preferences and follows persist across sessions.

A bounded LangChain tool-calling loop exposes eight tools across seven product capabilities:

| Capability | Tools and implementation |
| --- | --- |
| Personalisation | `get_reader_profile`, `update_preferences` |
| Ranking and briefing | `get_briefing` |
| Story tracking | `follow_story`, `what_changed` |
| News retrieval | `search_archive` |
| Simplification | Prepared language variants, available through briefing and archive retrieval |
| The article on screen | `read_open_article`, for a summary that ends with a question, or an answer from that article |
| Claim verification | `check_claim` — a bounded evidence investigation |

In the same model call that picks a tool, the LLM first judges the message itself. Small talk gets a short reply, unrelated work is turned down, and a message with two possible meanings gets a clarifying question. None of these searches the archive.

The LLM decides which operations to invoke; Python validates and executes them against the authenticated reader's profile. Readers can name a topic in their own words: “trains” becomes Railways, and an unclear or unknown word is asked about, never guessed. Persistent reader memory is separate from short-term conversational context. Preferred delivery times can be saved, although scheduled delivery is not implemented yet.

## Product and design choices

### Personalisation without overcorrection

Three levels of personalisation were considered: **explicit** choices (implemented), **behavioural** learning from reading patterns (a deliberately small first step, described below), and **cross-agent** import of reader-approved preferences to address the cold-start problem. The last remains a future opportunity. A reader can explore a topic without automatically changing their interests. Cross-agent integration could share selected preferences, not unrestricted access to another assistant's memory.

> Personalisation should help determine what deserves the reader's attention, not determine what version of reality the reader receives.

### Ranking for a finite reading experience

The current ranking is deterministic. Editorial priority and recency determine the lead; a limited boost for matching interests personalises the remaining selection. A tag the reader opens clearly more often than usual adds 0.1 of a point, against 1 for a chosen topic, so a habit only settles near ties. It is kept as counts per tag, fades each month, and can be seen and switched off in Profile. The briefing fits the chosen time or story limit, includes one article per story, makes room for meaningful followed-story updates and encourages variety among similarly ranked stories.

Different news has different rates of decay: an election result loses urgency faster than an investigation. The current recency rule is a baseline, with story-specific decay a possible refinement. With sufficient feedback, a statistical model could learn the relative importance of ranking signals. Clicks and dwell time alone, however, would be poor optimisation objectives for a product intended to help readers feel informed rather than keep them scrolling.

### Follow stories, not just articles

A developing event can have multiple reports, explainers, corrections and genuine updates. The tracker distinguishes material developments from contextual coverage and retains a per-reader checkpoint so it can explain what changed since the reader last checked. Seeing an update in a briefing or in the followed stories list, or opening it, moves that checkpoint. When nothing is newer, Khabri names the most recent report. Repeated coverage should not consume multiple slots in a briefing.

### Simplification and inquiry

Articles have prepared Simple, Standard and Professional summaries, along with three questions and evidence-linked answers. Reading difficulty is independent of the reading budget. The aim is to simplify language without sacrificing numbers, dates, attribution or uncertainty, and to help readers ask questions beyond the headline.

### Search by meaning and by words

Readers rarely use a report's own words: “Will my home loan get more expensive?” should find a report on the repo rate. Each article's summary, saved questions and paragraphs are stored with their meaning as numbers (pgvector), and a question is compared with them. Shared words add a little, which keeps names and figures exact. The numbers come from a small model built into Supabase, so a search uses no paid model call. If that step is slow or down, search carries on with words alone. On the 30 test questions, the right report comes first for 80%, up from 67% with words alone, and in the top three for all of them, up from 93%.

### Claim verification

Readers can paste text, a link or a picture. Khabri reads the page or picture only to find the claim, and asks when it isn’t clear what to check or the page can’t be opened. The checker identifies up to three propositions, retrieves dated evidence through the archive search and uses an LLM to assess each as supported, contradicted, disputed, unresolved or not in the archive. It can refine its search once when evidence is insufficient. Every passage records whether each fact is confirmed, claimed, disputed or not known, and a verdict can never be firmer than the evidence it cites. The checker always reads the latest reports of the same story, and the newest one that addresses the claim decides. When the archive has nothing on a claim, OpenAI models can search the web once for better names and keywords, and the archive is searched again. The web never decides a verdict: if the archive still has no report, the result is “Not in our archive”, naming websites that cover it. Citations are checked against retrieved passages, and underlying sources are identified so repeated reporting is not mistaken for independent corroboration. Date-aware retrieval distinguishes what was known at a given time from subsequent reporting.

For example, one December report covers a dispute over how many bollards stand on the Yamuna floodplain: 398 or 212. Khabri reports it as disputed and gives both counts. This is an assessment against the demo archive, not an unrestricted fact-check of the internet.

## Architecture

The news-specific intelligence sits in reusable backend functions rather than entirely in an LLM prompt. This keeps editorial rules consistent across interfaces, gives the publisher control and makes the system easier to audit and extend.

```mermaid
flowchart TB
    Web[Next.js web application] --> API[FastAPI backend]
    WA[WhatsApp private trial] -. Twilio webhook .-> API
    API --> Direct[Direct application operations]
    API --> Agent[LangChain tool-calling loop]
    Agent <--> Models[OpenAI / configurable model endpoint]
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

The web interface uses **Next.js on Vercel**, with a **FastAPI/Python** backend, **LangChain** for agent orchestration and **PostgreSQL on Supabase** for the archive and reader state. OpenAI's gpt-6-luna handles chat and keyword extraction, and gpt-6.2-sol checks claims against the evidence. Models and the provider endpoint are configurable.

A normal briefing requires **zero LLM calls**: prepared summaries and answers are reused, while ranking and profile updates run in code. Models are invoked where interpretation adds value. The agent limits each request to four model calls (six when web search is available) and eight tool calls, including nested verification, and uses short-lived caching. Tool traces expose calls, model usage and latency.

Code: [agent](backend/news_agent.py) · [ranking](backend/news_feed/ranking.py) · [retrieval](backend/news_search.py) · [verification](backend/check_claim.py) · [model configuration](backend/llm.py).

## Demo newsroom archive

The prototype uses **599 demo records across 503 stories**, covering real events from October to December 2026. They were written for this project in fresh words and are labelled as demo records. They are not Indian Express reporting. Each article is stored in paragraphs with their sources, so Khabri can show what an answer is based on. The PostgreSQL archive also holds stories, two levels of topics, prepared summaries and questions, and reader preferences, follows and accounts.

The relational structure allows multiple readers to follow the same story independently and multiple articles or passages to reference the same source. In production, an authorised newsroom feed or export would replace this demo corpus. The demo does not access live Indian Express content or subscription systems.

## WhatsApp as a second distribution channel

Readers often encounter questionable claims on WhatsApp itself. A publisher-owned chat could let them forward a message for checking, request briefings, follow stories and configure preferences without switching applications.

The [Twilio webhook](backend/whatsapp.py) reuses the same news functions and archive. **Inbound communication is working:** WhatsApp messages reach the backend and can be processed by the agent. The current guided trial runs in preview mode, generating and recording responses server-side without sending custom replies back to WhatsApp. End-to-end outbound delivery requires a sender configuration that supports free-form replies.

## Evaluation and next steps

Three small evaluations are in place. Each writes an Excel workbook, and most questions check more than one thing, to keep model costs low:

- [Tool calling](backend/eval_tool_calling.py): 20 messages, each asked three times. Does Khabri pick the right action with the right details, ask when a message is unclear, and turn down unrelated work? Scored on average and on getting it right every time.
- [Search](backend/eval_search.py): 30 questions with known answers. How often is the right report first, in the top three, or returned at all? It calls no chat model.
- [Fact check](backend/eval_fact_check.py): 6 claims covering 7 facts. Is the verdict right, does it cite the right report, and is it ever confident but wrong?

All three can be started by hand from GitHub: [Actions, Run an evaluation](https://github.com/dhruwanda/ask-khabri/actions/workflows/run-evaluation.yml). Tool calling runs Search too, so an improvement in one can’t hide a drop in the other. They never run on their own, and the latest results are in [eval-results](eval-results). Each script also explains how to run it on a computer.

Still to evaluate: whether briefings respect reading budgets and retain important news, whether memory and story updates behave correctly, and whether simplification preserves attribution and uncertainty. Track latency and model usage alongside task success and the reader's sense of being informed.

Next: complete WhatsApp delivery, implement scheduled briefings, expand evaluation and explore an authorised publisher archive. Cross-agent personalisation can follow.

## Running the prototype

The [hosted demo](https://ask-khabri.vercel.app) is the easiest way to explore Khabri. Local development requires a populated PostgreSQL database and backend model credentials (see [environment configuration](backend/.env.example)), along with the Python backend and Next.js frontend. The database installers and seed data are maintained separately, so the repository is not yet a self-contained local installation.

## Design influences

- [Julie Young's Brain Rot Bot](https://web.inma.org/blogs/young-audiences-initiative/post.cfm/in-the-age-of-agents-a-young-subscriber-built-her-own-news-bot): finite, reader-configured briefings, and implications of agent-based access to journalism.
- [Faye D'Souza on news selection](https://www.onmanorama.com/news/business/2026/02/26/faye-dsouza-digital-journalist-techspectations.html): citizen relevance and editorial judgement, rather than seeking indefinite attention.
- [FinanceRadar](https://financeradar.news/about): grouping repetitive coverage into developing events and ranking material updates.
