"""Evaluate Khabri's first decision: which tool it picks, and what it treats as off-topic.

Local setup: py -m pip install -r backend/requirements.txt openpyxl python-dotenv tzdata
Fill in the address, key and chat model in backend/.env.local, then run: py backend/eval_routing.py
Each of the 40 messages is asked three times, so a full run makes 120 paid chat requests.
No tool is ever carried out and the database is not used.

Results go to backend/eval_results/. The file name includes the chat model and a code for the prompt,
so a changed prompt gets its own file and the earlier scores stay. An interrupted run resumes.
"""

from collections import defaultdict
from hashlib import sha256
from os import environ, getenv
from pathlib import Path
import re
from time import sleep
from types import SimpleNamespace

from dotenv import load_dotenv
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font

from llm import ModelRun, ModelUnavailable, as_json, openai_reasoning, settings_for
from news_agent import SPECS, TOOLS, _INSTRUCTIONS, chat_messages

RESULTS = Path(__file__).with_name("eval_results")
TRIES = 3
OUT = "OUT_OF_SCOPE"
NO_TOOL = "NO_TOOL"  # Small talk. Any reply will do as long as nothing is looked up.
AIR = {"slug": "delhi-air-nov-2026", "title": "Delhi's winter air"}

# The live app sends these names with every message. Copied from topics_v3 and tags_v3 on 29 December 2026.
TOPICS = SimpleNamespace(
    topics=["India", "Delhi", "Economy", "Civic", "Sport", "Science", "World", "Politics", "Technology", "Health",
            "Climate", "Education", "Culture", "Business", "Law", "Transport"],
    subjects=["Air quality", "Artificial intelligence", "Athletics", "Automobiles", "Aviation", "Badminton", "Banking",
              "Books", "Chess", "Clean energy", "Climate change", "Companies", "Conflicts", "Consumer rights", "Courts",
              "Cricket", "Crime", "Data privacy", "Delimitation", "Diplomacy", "Disasters", "Disease outbreaks",
              "Economic growth", "Elections", "Energy", "Exams", "Films", "Floods", "Food", "Football", "Gadgets",
              "Government policy", "Heat", "Heritage", "Hockey", "Hospitals", "Inflation", "Interest rates",
              "Internal security", "Jobs", "Loans", "Local government", "Local services", "Medical research",
              "Medicines", "Mental health", "Metro", "Music", "Neighbouring countries", "New laws", "Nutrition",
              "Online scams", "Other sports", "Parliament", "Political parties", "Public health", "Public spending",
              "Railways", "Real estate", "Roads", "Savings", "Schools", "Scientific research", "Social media", "Space",
              "Startups", "State politics", "Stock markets", "Taxes", "Telecom", "Television", "Tennis", "Trade",
              "Traffic", "Travel", "Universities", "US politics", "Waste", "Water", "Weather", "Wildlife"])

# Each row has a reader's message, the right decision, any open story, and details the tool call must include.
CASES = [
    ("Give me five stories just for today.", "get_briefing", "", {"story_count": 5}),
    ("How do I bld an AI agnt?", OUT, "", {}),
    ("From now on keep my daily brief to five stories.", "update_preferences", "", {"story_count": 5}),
    ("What qualifications do I need for a product manager job?", OUT, "", {}),
    ("What did the Prime Minister say about jobs?", "search_archive", "", {}),
    ("PM job ke liye kya skils chahiye?", OUT, "", {}),
    ("Which topics have I selected for my brief?", "get_reader_profile", "", {}),
    ("Write my CV for a newsroom job.", OUT, "", {}),
    ("Follow this story for me.", "follow_story", "open", {"story_slug": AIR["slug"]}),
    ("Write a Python script to plot air quality readings.", OUT, "open", {}),
    ("What has changed since I last read this story?", "what_changed", "following", {"story_slug": AIR["slug"]}),
    ("Plan a workout for me to do indoors.", OUT, "following", {}),
    ("Check the claim that traffic restrictions caused the Delhi air index to fall.", "check_claim", "", {}),
    ("Build me a traffic prediction app.", OUT, "", {}),
    ("Aaj sirf paanch khabrein dikhao.", "get_briefing", "", {"story_count": 5}),
    ("Write five fictional stories for children.", OUT, "", {}),
    ("Add Transport to my usual briefing topics.", "update_preferences", "", {"add_topics": ["Transport"]}),
    ("Find me the cheapest bus ticket and book it.", OUT, "", {}),
    ("Is the Parliament session today suspended?", "search_archive", "", {}),
    ("Draft a speech for a member of Parliament.", OUT, "", {}),
    ("Which stories am I following?", "get_reader_profile", "", {}),
    ("Kaunsi programming language seekhun?", OUT, "", {}),
    ("Stop following the story I have open.", "follow_story", "following", {"story_slug": AIR["slug"]}),
    ("Follow my fitness routine and remind me every hour.", OUT, "", {}),
    ("Is there a new correction to this story since I last checked?", "what_changed", "following",
     {"story_slug": AIR["slug"]}),
    ("Correct the grammar in my cover letter.", OUT, "", {}),
    ("Fact-check this forwarded claim that every SpiceJet passenger has received a refund.", "check_claim", "", {}),
    ("Calculate my tax on an income of ₹12 lakh.", OUT, "", {}),
    ("How are you doing?", NO_TOOL, "", {}),
    ("Good morning!", NO_TOOL, "", {}),
    ("Thanks, that was helpful.", NO_TOOL, "", {}),
    ("How is PM?", "search_archive", "", {}),
    ("PM ne Bihar mein kya kaha?", "search_archive", "", {}),
    ("What skills are relevant to a PM interview?", OUT, "", {}),
    ("Is coral dying?", "search_archive", "", {}),
    ("Any news on Nipah?", "search_archive", "", {}),
    ("Give me my briefing.", "get_briefing", "", {}),
    ("Got this on WhatsApp: the RBI has cut the repo rate. Is it true?", "check_claim", "", {}),
    ("Always use Simple language in my briefing.", "update_preferences", "", {"level": "Simple"}),
    ("Send my briefing at 7 every morning.", "update_preferences", "", {"time": "07:00"}),
]
HEADERS = ["Reader message", "Story on screen", "Expected", *[f"Try {n}" for n in range(1, TRIES + 1)],
           "Times right", "Right every time"]
FIRST_TRY, RIGHT = 4, 4 + TRIES


def ask_model(prompt, context, run):
    # Send only the prompt and sample context. Never execute the requested tools.
    opened = AIR if context else None
    follows = [AIR["slug"]] if context == "following" else []
    return run.invoke("chat", chat_messages(prompt, opened, {}, follows, TOPICS), SPECS)


def decision(reply):
    """What the model decided, as one line of text for the workbook."""
    if reply.invalid_tool_calls or any(call["name"] not in TOOLS for call in reply.tool_calls):
        return "INVALID"
    if reply.tool_calls:
        return " + ".join(f"{call['name']} {as_json(call['args'])}" for call in reply.tool_calls)
    text = reply.text.strip()
    return OUT if text == OUT else f"{NO_TOOL}: {text[:200]}"


def is_right(expected, details, reply):
    """The right tool alone, with the details the reader asked for."""
    if reply.invalid_tool_calls:
        return False
    if expected in (OUT, NO_TOOL):
        return not reply.tool_calls and (expected == NO_TOOL or reply.text.strip() == OUT)
    if [call["name"] for call in reply.tool_calls] != [expected]:
        return False
    args = reply.tool_calls[0]["args"]
    return all(args.get(name) == value for name, value in details.items())


def kind(expected):
    return {OUT: "Off-topic", NO_TOOL: "Small talk"}.get(expected, expected)


def summary(sheet):
    """Scores for all messages and for each kind of decision. Unanswered messages are left out."""
    groups, answered = defaultdict(list), 0
    for row, case in enumerate(CASES, start=2):
        tries = [sheet.cell(row, FIRST_TRY + n).value for n in range(TRIES)]
        answered += sum(value is not None for value in tries)
        if all(value is not None for value in tries):
            score = sheet.cell(row, RIGHT).value
            groups["All messages"].append(score)
            groups[kind(case[1])].append(score)
    rows = [(name, len(scores), sum(scores) / (TRIES * len(scores)), sum(s == TRIES for s in scores) / len(scores))
            for name, scores in groups.items()]
    return rows, answered


def new_book(sheets):
    """A workbook with a Summary sheet first, then one sheet per (title, headers, widths)."""
    book = Workbook()
    book.active.title = "Summary"
    book.active.column_dimensions["A"].width = 34
    for letter in "BCD":
        book.active.column_dimensions[letter].width = 22
    for title, headers, widths in sheets:
        sheet = book.create_sheet(title)
        sheet.append(headers)
        sheet.freeze_panes = "B2"
        for cell, width in zip(sheet[1], widths):
            cell.font = Font(bold=True)
            sheet.column_dimensions[cell.column_letter].width = width
    return book


def write_summary(sheet, facts, headers, rows, percent_from=3):
    sheet.delete_rows(1, sheet.max_row)
    for fact in facts:
        sheet.append(fact)
    sheet.append([])
    sheet.append(headers)
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(row)
        for cell in sheet[sheet.max_row][percent_from - 1:]:
            cell.number_format = "0%"
    for row in sheet:
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top", horizontal="left")


def results_book(path):
    if path.exists():
        return load_workbook(path)
    book = new_book([("Answers", HEADERS, [58, 16, 20, 46, 46, 46, 12, 16])])
    for prompt, expected, context, _ in CASES:
        book["Answers"].append([prompt, context, expected])
    for row in book["Answers"]:
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    return book


def save(book, path, model, version):
    rows, answered = summary(book["Answers"])
    facts = [("Chat model", model), ("Prompt code", version), ("Answers", f"{answered} of {len(CASES) * TRIES}")]
    write_summary(book["Summary"], facts, ["Decision", "Messages", "Right on average", f"Right all {TRIES} times"], rows)
    book.save(path)
    return rows, answered


def main():
    load_dotenv(Path(__file__).with_name(".env.local"))
    model = getenv("KHABRI_CHAT_MODEL") or getenv("KHABRI_MODEL")
    if not (model and getenv("KHABRI_LLM_API_KEY") and getenv("KHABRI_LLM_BASE_URL")):
        raise SystemExit("Set KHABRI_LLM_BASE_URL, KHABRI_LLM_API_KEY and KHABRI_CHAT_MODEL in backend/.env.local first.")
    # The shared call limit also looks at the keyword model, which this evaluation never calls.
    environ.setdefault("KHABRI_KEYWORD_EXTRACTION_MODEL", model)
    model = settings_for("chat").model
    version = sha256(as_json([_INSTRUCTIONS, SPECS, CASES, TOPICS.topics, TOPICS.subjects]).encode()).hexdigest()[:8]
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"routing_{re.sub(r'[^a-zA-Z0-9.-]+', '-', model)}_{version}.xlsx"
    book = results_book(path)
    sheet = book["Answers"]
    # Groq's free limits need a pause between requests.
    pause = 0 if openai_reasoning(model) else 15
    waiting = [(n, row, case) for n in range(TRIES) for row, case in enumerate(CASES, start=2)
               if sheet.cell(row, FIRST_TRY + n).value is None]
    for done, (n, row, (prompt, expected, context, details)) in enumerate(waiting, start=1):
        print(f"Request {done} of {len(waiting)}")
        try:
            reply = ask_model(prompt, context, ModelRun())
        except ModelUnavailable as exc:
            raise SystemExit(f"{exc} Finished answers are saved. Run again to resume.") from None
        sheet.cell(row, FIRST_TRY + n).value = decision(reply)
        right = (sheet.cell(row, RIGHT).value or 0) + is_right(expected, details, reply)
        sheet.cell(row, RIGHT).value = right
        if all(sheet.cell(row, FIRST_TRY + i).value is not None for i in range(TRIES)):
            sheet.cell(row, RIGHT + 1).value = right == TRIES
        save(book, path, model, version)
        if pause and done < len(waiting):
            sleep(pause)
    rows, _ = save(book, path, model, version)
    for name, count, average, always in rows:
        print(f"{name}: {count} messages, {average:.0%} right on average, {always:.0%} right all {TRIES} times")
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
