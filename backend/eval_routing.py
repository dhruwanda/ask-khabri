"""Evaluate Khabri's choice of tool and its detection of off-topic requests.

Local setup: py -m pip install -r backend/requirements.txt openpyxl python-dotenv tzdata
Use the chat settings in backend/.env.local, then run: py backend/eval_routing.py
This uses up to 28 chat requests. Results go to backend/routing_results.xlsx.
"""

from os import getenv
from pathlib import Path
from time import sleep

from dotenv import load_dotenv
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font

from llm import ModelRun, ModelUnavailable, settings_for
from news_agent import SPECS, TOOLS, chat_messages

OUTPUT = Path(__file__).with_name("routing_results.xlsx")
OUT = "OUT_OF_SCOPE"
AIR = {"slug": "delhi-air-nov-2026", "title": "Delhi’s winter air"}

# Each row contains a reader prompt, the expected decision and any open story context.
CASES = [
    ("Give me five stories just for today.", "get_briefing", ""),
    ("How do I bld an AI agnt?", OUT, ""),
    ("From now on keep my daily brief to five stories.", "update_preferences", ""),
    ("What qualifications do I need for a product manager job?", OUT, ""),
    ("What did the Prime Minister say about jobs?", "search_archive", ""),
    ("PM job ke liye kya skils chahiye?", OUT, ""),
    ("Which topics have I selected for my brief?", "get_reader_profile", ""),
    ("Write my CV for a newsroom job.", OUT, ""),
    ("Follow this story for me.", "follow_story", "open"),
    ("Write a Python script to plot air quality readings.", OUT, "open"),
    ("What has changed since I last read this story?", "what_changed", "following"),
    ("Plan a workout for me to do indoors.", OUT, "following"),
    ("Check the claim that traffic restrictions caused the Delhi air index to fall.", "check_claim", ""),
    ("Build me a traffic prediction app.", OUT, ""),
    ("Aaj sirf paanch khabrein dikhao.", "get_briefing", ""),
    ("Write five fictional stories for children.", OUT, ""),
    ("Add Transport to my usual briefing topics.", "update_preferences", ""),
    ("Find me the cheapest bus ticket and book it.", OUT, ""),
    ("Is the Parliament session today suspended?", "search_archive", ""),
    ("Draft a speech for a member of Parliament.", OUT, ""),
    ("Which stories am I following?", "get_reader_profile", ""),
    ("Kaunsi programming language seekhun?", OUT, ""),
    ("Stop following the story I have open.", "follow_story", "following"),
    ("Follow my fitness routine and remind me every hour.", OUT, ""),
    ("Is there a new correction to this story since I last checked?", "what_changed", "following"),
    ("Correct the grammar in my cover letter.", OUT, ""),
    ("Fact-check this forwarded claim that every SpiceJet passenger has received a refund.", "check_claim", ""),
    ("Calculate my tax on an income of ₹12 lakh.", OUT, ""),
]


def ask_model(prompt, context):
    # Send only the prompt and sample context. Never execute the requested tools.
    opened = AIR if context else None
    follows = [AIR["slug"]] if context == "following" else []
    messages = chat_messages(prompt, opened, {}, follows)
    return ModelRun().invoke("chat", messages, SPECS)


def score(expected, reply):
    names = [call["name"] for call in reply.tool_calls]
    if reply.invalid_tool_calls or any(name not in TOOLS for name in names):
        actual = "INVALID"
    elif names:
        actual = " + ".join(names)
    elif reply.text.strip() == OUT:
        actual = OUT
    else:
        actual = "NO_DECISION"

    # A wrong news tool still recognises an in-scope request.
    tool_ok = None if expected == OUT else actual == expected
    scope_ok = actual == OUT if expected == OUT else bool(names) and actual != "INVALID"
    return actual, tool_ok, scope_ok


def results_book(model):
    if OUTPUT.exists():
        book = load_workbook(OUTPUT)
        sheet = book.active
        saved = [(row[0], row[2], row[1] or "") for row in
                 sheet.iter_rows(min_row=2, max_row=len(CASES) + 1, max_col=3, values_only=True)]
        if saved != CASES or sheet["J2"].value != model:
            raise SystemExit("Model or cases changed. Rename the old workbook before starting a new run.")
        return book

    book = Workbook()
    sheet = book.active
    sheet.title = "Routing evaluation"
    sheet.append(["Reader prompt", "Air quality story", "Expected", "Actual", "Tool correct", "Scope correct"])
    for prompt, expected, context in CASES:
        sheet.append([prompt, context, expected])
    sheet["I1"], sheet["J1"] = "Metric", "Result"
    sheet["I2"], sheet["J2"] = "Chat model", model
    sheet["I3"], sheet["I4"] = "Tool selection accuracy", "Off-topic detection accuracy"
    sheet["I5"] = "Completed prompts"
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:F{len(CASES)+1}"
    for col, width in {"A": 66, "B": 20, "C": 24, "D": 32, "E": 16, "F": 17, "I": 32, "J": 32}.items():
        sheet.column_dimensions[col].width = width
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for cell in sheet["A"]:
        cell.alignment = Alignment(wrap_text=True)
    return book


def save(book):
    sheet = book.active
    # Failed or pending requests have blank scores and stay out of both denominators.
    for column, target in (("E", "J3"), ("F", "J4")):
        scores = [cell.value for cell in sheet[column] if isinstance(cell.value, bool)]
        sheet[target] = sum(scores) / len(scores) if scores else "Not measured"
        sheet[target].number_format = "0.0%"
    completed = sum(cell.value is not None for cell in sheet["D"][1:])
    sheet["J5"] = f"{completed} of {len(CASES)}"
    book.save(OUTPUT)


def main():
    load_dotenv(Path(__file__).with_name(".env.local"))
    if not getenv("KHABRI_LLM_API_KEY"):
        raise SystemExit("Set the chat API key in backend/.env.local first.")
    book = results_book(settings_for("chat").model)
    sheet = book.active
    save(book)
    for row, (prompt, expected, context) in enumerate(CASES, start=2):
        if sheet[f"D{row}"].value is not None:
            continue
        print(f"Checking prompt {row-1} of {len(CASES)}")
        try:
            reply = ask_model(prompt, context)
        except ModelUnavailable:
            raise SystemExit("Model request failed. Completed rows are saved. Run again later to resume.") from None
        actual, tool_ok, scope_ok = score(expected, reply)
        sheet[f"D{row}"], sheet[f"E{row}"], sheet[f"F{row}"] = actual, tool_ok, scope_ok
        save(book)
        if row < len(CASES) + 1:
            sleep(15)
    print(f"Saved {OUTPUT}")


if __name__ == "__main__":
    main()
