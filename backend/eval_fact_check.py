"""Fact check evaluation: the verdict, the report it rests on, and wrong answers given with confidence.

Local setup (Python 3.10 or later): python3 -m pip install -r backend/requirements.txt openpyxl python-dotenv tzdata
Fill in the database, key and all three model settings in backend/.env.local, then run: python3 backend/eval_fact_check.py
On Windows, type py instead of python3. Or press Run in GitHub: Actions, "Run an evaluation".
Six claims make about 15 paid model requests. The reasoning model is the costly one.

The date is fixed, so later reports do not change the right verdict. A fixed date also means no web search.
Every run saves a new workbook in backend/eval_results/. To see whether verdicts are consistent, compare runs.
"""

from collections import Counter
from datetime import datetime
from pathlib import Path
import re
from types import SimpleNamespace

from dotenv import load_dotenv
from openpyxl.styles import Alignment

from check_claim import ClaimRequest, check_claim
from eval_tool_calling import RESULTS, new_book, write_summary
from llm import ModelRun, ModelUnavailable, TurnLimit, settings_for

AS_OF = datetime.fromisoformat("2026-12-29T23:59:00+05:30")
FIRM = {"supported", "contradicted"}

# What each claim tests, the claim, and its parts. A part has words that identify it (none means the whole claim),
# the right verdict, and the reports it may rest on.
CASES = [
    ("A newer report overtakes an older one", "56 wild elephants from Hassan are being moved to the Bhadra forest.",
     [("", "contradicted", {"karnataka-halts-elephant-move-bhadra"})]),
    ("Two official accounts conflict", "There are 398 bollards marking the Yamuna floodplain in Delhi.",
     [("", "disputed", {"yamuna-floodplain-398-or-212-bollards-dda"})]),
    ("One person says it, nobody has confirmed it",
     "Managers at the Asansol coal mine ignored a gas warning before the explosion.",
     [("", "unresolved", {"asansol-mine-warnings-ignored-claim"})]),
    ("A true claim, written in Hinglish", "RBI ne December mein repo rate badha kar 6% kar diya.",
     [("", "supported", {"rbi-raises-repo-rate-6-december", "repo-rate-increase-home-loan-emi",
                         "home-loan-rates-925-percent-knight-frank", "rbi-december-economy-report-households-prices"})]),
    ("Two facts in one claim, true at different times",
     "New applications for the PM Surya Ghar scheme are paused, and will open again on January 4.",
     [("paus", "supported", {"pm-surya-ghar-rooftop-solar-applications-paused", "amarda-odisha-model-solar-village",
                             "pm-surya-ghar-applications-reopen-january-4"}),
      ("open|resum|restart|january", "supported",
       {"pm-surya-ghar-applications-reopen-january-4", "amarda-odisha-model-solar-village"})]),
    ("Nothing in the archive", "Kerala has made Kathakali a compulsory subject in all government schools.",
     [("", "not_covered", set())]),
]
HEADERS = ["What it tests", "Claim", "Right verdict", "Khabri's verdict", "Verdict right", "Right report cited",
           "Confident but wrong", "Khabri's explanation"]


def score(part, findings):
    """Judge one part of a claim: verdict right, right report cited, and firm but wrong."""
    words, verdict, reports = part
    mine = [f for f in findings if re.search(words, f["text"], re.I)]
    given = [f["verdict"] for f in mine]
    cited = {citation.split("#")[0] for f in mine for citation in f["citations"]}
    return {"given": " and ".join(given) or "No finding", "right": bool(given) and set(given) == {verdict},
            "cited": bool(cited & reports) if reports else not cited,
            "confident_wrong": any(v in FIRM and v != verdict for v in given),
            "explanation": "\n".join(f["explanation"] for f in mine)}


def check_all(dsn):
    """One result for each part of each claim, or None if the model failed, and the tokens each model used."""
    reader, results, tokens = SimpleNamespace(dsn=dsn), [], Counter()
    for number, (_, text, parts) in enumerate(CASES, start=1):
        print(f"Claim {number} of {len(CASES)}")
        run = ModelRun()
        try:
            findings = check_claim(reader, ClaimRequest(text=text, as_of=AS_OF), run)["findings"]
            results.append([score(part, findings) for part in parts])
        except (ModelUnavailable, TurnLimit) as exc:
            print(exc)
            results.append(None)
        for call in run.calls:
            tokens[call["model"]] += call.get("tokens") or 0
    return results, tokens


def write_results(results, tokens, path):
    book = new_book([("Claims", HEADERS, [30, 44, 16, 18, 14, 18, 18, 60])])
    for (tests, text, parts), scores in zip(CASES, results):
        for (_, verdict, _), s in zip(parts, scores or [None] * len(parts)):
            book["Claims"].append([tests, text, verdict, *([s["given"], s["right"], s["cited"], s["confident_wrong"],
                                                            s["explanation"]] if s else ["The model failed"])])
    for row in book["Claims"]:
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    done = [s for scores in results if scores for s in scores]
    total = sum(len(parts) for _, _, parts in CASES)  # A claim that got no answer counts as not right.
    rows = [(label, f"{sum(s[key] for s in done)} of {total}") for label, key in
            (("Verdict right", "right"), ("Right report cited", "cited"), ("Confident but wrong", "confident_wrong"))]
    rows.append(("No answer", f"{total - len(done)} of {total}"))
    facts = [("Reports up to", AS_OF.strftime("%d %B %Y")), ("Reasoning model", settings_for("reasoning").model)]
    facts += [(f"Tokens, {model}", count) for model, count in tokens.items()]
    write_summary(book["Summary"], facts, ["Measure", "Facts checked"], rows)
    path.parent.mkdir(exist_ok=True)
    book.save(path)
    return rows


def main():
    load_dotenv(Path(__file__).with_name(".env.local"))
    from main import database_url  # Imported here because it loads the whole app.

    results, tokens = check_all(database_url())
    path = RESULTS / f"fact-check_{datetime.now():%Y-%m-%d_%H%M}.xlsx"
    for label, count in write_results(results, tokens, path):
        print(f"{label}: {count}")
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
