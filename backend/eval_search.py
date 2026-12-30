"""Evaluate archive search: does it bring back the right report, and how high up?

Local setup (Python 3.10 or later): python3 -m pip install -r backend/requirements.txt openpyxl python-dotenv tzdata
Fill in the database settings in backend/.env.local, then run: python3 backend/eval_search.py
On Windows, type py instead of python3.
It calls no chat model and costs nothing. Search by meaning uses Supabase's built-in model, and if that is
unavailable a warning says that the run measured words alone. It only reads the database.

Each question goes to the app's own search as typed. In chat a model picks the words first, so this measures
the search alone. The date is fixed, so later reports do not change which one is right.
Every run saves a new workbook in backend/eval_results/.
"""

from collections import defaultdict
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from openpyxl.styles import Alignment

from eval_tool_calling import RESULTS, new_book, write_summary
from news_search import ArchiveSearch, search_archive

AS_OF = datetime.fromisoformat("2026-12-29T23:59:00+05:30")
SAME, OTHER, NEWEST = "Same words as the report", "Different words", "Newest report of the story"

# Each row has the kind of question, a reader's question, and the reports that answer it.
CASES = [
    (SAME, "bollards on the Yamuna floodplain", ["yamuna-floodplain-398-or-212-bollards-dda"]),
    (SAME, "Who won the Booker Prize?", ["booker-prize-2026-end-of-everything"]),
    (SAME, "When do CBSE board exams start?", ["cbse-2027-board-exam-dates"]),
    (SAME, "Did Dhoni retire from the IPL?", ["dhoni-retires-ipl-csk-mentor"]),
    (SAME, "What is the UPI fee for traders?", ["upi-fee-five-rupees-traders-wholesalers"]),
    (SAME, "When will the Harbour Line reach Borivali?", ["harbour-line-goregaon-borivali-march-2029"]),
    (SAME, "Who is the new chief executive of HDFC Bank?",
     ["anup-bagchi-takes-charge-hdfc-bank", "hdfc-bank-names-anup-bagchi-ceo"]),
    (OTHER, "Is coral dying?", ["coral-reefs-96-percent-critically-endangered-iucn"]),
    (OTHER, "Did India get jobs from PLI schemes?", ["factory-incentives-jobs-target-missed"]),
    (OTHER, "Which bank gives compensation for failed payment?", ["rbi-failed-digital-payment-100-rupees-day"]),
    (OTHER, "Is the road from Srinagar to Jammu open?",
     ["kashmir-highway-light-vehicles-special-trains", "kashmir-snowfall-13-dead-highway-closed"]),
    (OTHER, "Are floods in the Ganga getting worse?", ["ganga-brahmaputra-floods-every-two-years-2080"]),
    (OTHER, "Will Bengaluru run out of water this summer?", ["bengaluru-30-of-183-lakes-full-poor-monsoon"]),
    (OTHER, "Can shops charge me extra for paying by phone?",
     ["upi-fee-five-rupees-traders-wholesalers", "upi-merchant-fee-postponed-after-diwali"]),
    (OTHER, "My flight was cancelled, can I get my money back?", ["spicejet-passenger-refund-rights"]),
    (OTHER, "Will the bank return money lost to a fake police call?", ["supreme-court-digital-arrest-banks-pay"]),
    (OTHER, "How did shares do in November?", ["sensex-nifty-best-november-21-years"]),
    (OTHER, "Will my home loan get more expensive?",
     ["repo-rate-increase-home-loan-emi", "home-loan-rates-925-percent-knight-frank"]),
    (OTHER, "Are vegetables getting costlier?",
     ["retail-inflation-november-617", "karnataka-onion-garlic-prices-rise-drought"]),
    (OTHER, "Do cancer patients pay less for medicine now?", ["cancer-medicines-cheaper-137-drugs"]),
    (OTHER, "Can I take out my provident fund sooner?", ["epfo-lower-minimum-balance-two-month-withdrawal"]),
    (NEWEST, "Is SpiceJet flying again?",
     ["spicejet-chairman-offers-to-quit", "spicejet-denies-fund-diversion-5500-crore",
      "spicejet-grounded-until-december-31"]),
    (NEWEST, "What is the repo rate now?",
     ["rbi-raises-repo-rate-6-december", "repo-rate-increase-home-loan-emi", "home-loan-rates-925-percent-knight-frank",
      "rbi-december-economy-report-households-prices"]),
    (NEWEST, "Were the Karnataka elephants moved to Bhadra?", ["karnataka-halts-elephant-move-bhadra"]),
    (NEWEST, "Is PM Surya Ghar rooftop solar paused?",
     ["pm-surya-ghar-applications-reopen-january-4", "amarda-odisha-model-solar-village"]),
    (NEWEST, "How many Nipah cases are there in Telangana?",
     ["nipah-telangana-no-new-cases-december-27", "nipah-first-contacts-discharged"]),
    (NEWEST, "Are Stage 3 pollution curbs still on in Delhi?", ["delhi-stage-3-curbs-lifted-november"]),
    (NEWEST, "Is the delimitation bill law now?",
     ["president-signs-delimitation-bills", "president-assent-delimitation-womens-quota-law"]),
    (NEWEST, "Can I refuse food on Vande Bharat?", ["vande-bharat-meal-choice-restored"]),
    (NEWEST, "What is the unemployment rate now?", ["unemployment-november-2026-47-percent"]),
]
# The score to keep, measured on 30 December 2026 with 599 articles. Raise it when search gets better.
BASELINE = {"right report first": 0.8, "in the top 3": 1.0}
HEADERS = ["Question", "Kind", "Right report", "Place", "What search returned, in order"]


def place(expected, found):
    """Where the first right report appears, counting from 1. None if it is missing."""
    return next((n for n, slug in enumerate(found, start=1) if slug in expected), None)


def summary(places):
    """One row for all questions and one for each kind: how many, first, in the top 3, returned at all."""
    groups = defaultdict(list)
    for (kind, _, _), found_at in zip(CASES, places):
        groups["All questions"].append(found_at)
        groups[kind].append(found_at)
    return [(name, len(items), *[sum(p is not None and p <= top for p in items) / len(items) for top in (1, 3, 7)])
            for name, items in groups.items()]


def compare(rows):
    """One line that says whether search got worse than BASELINE, over all questions."""
    _, _, first, top, _ = rows[0]
    changes = [f"{name} {now:.0%}, was {was:.0%}" for (name, was), now in zip(BASELINE.items(), (first, top))]
    dropped = any(now < was for was, now in zip(BASELINE.values(), (first, top)))
    return ("SEARCH SCORE DROPPED: " if dropped else "No drop in the search score: ") + "; ".join(changes)


def write_results(results, path):
    """results holds the slugs returned for each question, in the order of CASES."""
    book = new_book([("Questions", HEADERS, [50, 27, 48, 8, 60])])
    places = [place(expected, found) for (_, _, expected), found in zip(CASES, results)]
    for (kind, question, expected), found, found_at in zip(CASES, results, places):
        book["Questions"].append([question, kind, " or ".join(expected), found_at or "Missing", "\n".join(found)])
    for row in book["Questions"]:
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    rows = summary(places)
    book["Summary"].column_dimensions["E"].width = 22
    write_summary(book["Summary"], [("Reports up to", AS_OF.strftime("%d %B %Y")), ("Compared with before", compare(rows))],
                  ["Kind of question", "Questions", "Right report first", "In the top 3", "Returned at all"], rows)
    path.parent.mkdir(exist_ok=True)
    book.save(path)
    return rows


def main():
    load_dotenv(Path(__file__).with_name(".env.local"))
    from main import database_url  # Imported here because it loads the whole app.

    dsn = database_url()
    results = []
    for _, question, _ in CASES:
        hits = search_archive(dsn, ArchiveSearch(terms=[question], as_of=AS_OF))
        results.append([article["slug"] for article in hits["articles"]])
    path = RESULTS / f"search_{datetime.now():%Y-%m-%d_%H%M}.xlsx"
    rows = write_results(results, path)
    for name, count, first, top, returned in rows:
        print(f"{name}: {count} questions, {first:.0%} first, {top:.0%} in the top 3, {returned:.0%} returned at all")
    print(compare(rows))
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
