"""Twilio WhatsApp entry point for the existing reader tools."""

from dataclasses import dataclass
import hmac
import logging
from os import getenv
import re
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, HTTPException, Request, Response
import psycopg
from psycopg.rows import dict_row
from twilio.request_validator import RequestValidator
from twilio.twiml.messaging_response import MessagingResponse

from accounts import whatsapp_profile
from check_claim import VERDICT_NAMES, ClaimRequest, check_claim
from llm import ModelRun, ModelUnavailable, TurnLimit
from news_agent import ChatRequest, chat_turn
from reader_actions import ProfileQuery, ReaderActions

logger = logging.getLogger("uvicorn.error.khabri.whatsapp")
WEBHOOK_URL = "https://ask-khabri.vercel.app/api/whatsapp"
ADDRESS = re.compile(r"whatsapp:(\+[1-9][0-9]{6,14})")
INDIA = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class IncomingMessage:
    sid: str
    phone: str
    text: str
    forwarded: bool


async def verified_message(request: Request) -> IncomingMessage:
    """Verify the complete signed form before trusting any sender or message fields."""
    token = getenv("TWILIO_AUTH_TOKEN", "").strip()
    account = getenv("TWILIO_ACCOUNT_SID", "").strip()
    destination = getenv("TWILIO_WHATSAPP_NUMBER", "").strip()
    if not token or not account or not ADDRESS.fullmatch(destination):
        raise HTTPException(503, "WhatsApp is not configured.")

    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Expected a Twilio form.")
    signature = request.headers.get("X-Twilio-Signature")
    if not signature or request.url.query:
        raise HTTPException(403, "Invalid webhook signature.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 65536:
            raise HTTPException(413, "Webhook form too large.")
        body.extend(chunk)
    try:
        pairs = parse_qsl(body.decode(), keep_blank_values=True, strict_parsing=True,
                          errors="strict", max_num_fields=150)
    except ValueError:
        raise HTTPException(400, "Invalid webhook form.") from None
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise HTTPException(400, "Duplicate webhook field.")

    # Twilio signs the exact public URL, including HTTPS, before Vercel rewrites it.
    url = getenv("TWILIO_WEBHOOK_URL", WEBHOOK_URL).strip()
    if not RequestValidator(token).validate(url, fields, signature):
        raise HTTPException(403, "Invalid webhook signature.")
    if fields.get("AccountSid") != account or fields.get("To") != destination:
        raise HTTPException(403, "Unexpected Twilio account or destination.")
    sender = ADDRESS.fullmatch(fields.get("From", ""))
    sid = fields.get("MessageSid", "")
    if not sender or not re.fullmatch(r"(?:SM|MM)[a-fA-F0-9]{32}", sid):
        raise HTTPException(400, "Invalid WhatsApp sender or message ID.")
    forwarded = any(fields.get(key, "").lower() == "true" for key in ("Forwarded", "FrequentlyForwarded"))
    text = fields.get("Body", "").strip() if fields.get("NumMedia", "0") == "0" else ""
    return IncomingMessage(sid, sender[1], text, forwarded)


def briefing_text(cards):
    if not cards:
        return "No stories fit this briefing."
    headlines = [f"{i}. {card['headline']}" for i, card in enumerate(cards, 1)]
    full = [f"{title}\n{card['summary']}" for title, card in zip(headlines, cards)]
    # Keep the whole edition together without cutting a qualification mid-sentence.
    lines = full if len("\n\n".join(full)) <= 1450 else headlines
    return "Demo news briefing\n\n" + "\n\n".join(lines)


def claim_text(result):
    passages = {p["citation_id"]: p for p in result["passages"]}
    lines = [result["text"]]
    for finding in result["findings"]:
        lines.append(f"{VERDICT_NAMES[finding['verdict']]} — {finding['text']}\n{finding['explanation']}")
        lines.extend(site["url"] for site in finding.get("websites", []))
        for citation in finding["citations"]:
            passage = passages[citation]
            date = passage["published_at"].astimezone(INDIA)
            lines.append(f"{passage['source_label']} · {date:%d %b %Y} · {citation}")
    return "\n".join(lines)


def chat_text(turn):
    """The web app renders structured results as cards. WhatsApp needs their text."""
    lines = []
    following = any(r["tool"] == "follow_story" for r in turn["results"])
    for result in turn["results"]:
        if result.get("choices"):
            lines.append(result["text"])
            lines.extend(f"{i}. {name}" for i, name in enumerate(result["choices"].values(), 1))
        elif "cards" in result:
            lines.append(briefing_text(result["cards"]))
        elif "findings" in result:
            lines.append(claim_text(result))
        else:
            # A search may only be an intermediate step in following a story.
            if result["tool"] == "search_archive" and (following or (turn["reply"] and not result.get("show_summaries"))):
                continue
            if result.get("text"):
                lines.append(result["text"])
            for article in result.get("articles", []):
                date = article["published_at"].astimezone(INDIA)
                lines.append(f"{date:%d %b %Y} · {article['headline']}\n{article['summary']}")
    return "\n\n".join(lines) or turn["reply"] or "I couldn't find a matching story in the demo archive."


def answer_message(message, reader, context, key, run):
    text = message.text
    if not text or len(text) > 3200 or "\x00" in text:
        return "Send a text message or a short excerpt of up to 3,200 characters.", None
    # Forwarded text supplies the claim. The archive supplies the evidence.
    if message.forwarded:
        with run.tool("check_claim"):
            result = check_claim(reader, ClaimRequest(text=text), run)
        return claim_text(result), None
    if text.casefold() == "ping":
        return "Pong. Khabri received your WhatsApp message.", None
    if text.casefold() == "profile":
        with run.tool("get_reader_profile"):
            result = reader.get_reader_profile(ProfileQuery())
        return result["text"], None

    turn = chat_turn(reader, ChatRequest(message=text, context=context), key, run)
    return chat_text(turn), turn["context"]


def process_message(dsn, message, reader_id):
    # Serialise turns for this reader across Vercel instances. The agent's own
    # database connections can still update the profile and story follows.
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ("whatsapp:" + reader_id,))
        profile = whatsapp_profile(conn, message.phone)
        if not profile or profile["reader_id"] != reader_id:
            conn.execute("UPDATE ie_mock.whatsapp_messages_v3 SET status='failed', processed_at=now() "
                         "WHERE message_sid=%s", (message.sid,))
            return None
        previous = conn.execute("""
            SELECT context_token FROM ie_mock.whatsapp_messages_v3
            WHERE reader_id=%s AND context_token IS NOT NULL
            ORDER BY received_at DESC LIMIT 1
        """, (reader_id,)).fetchone()
        context = previous["context_token"] if previous else None
        scope = f"whatsapp:{reader_id}:{message.phone}".encode()
        key = hmac.digest(getenv("TWILIO_AUTH_TOKEN").strip().encode(), scope, "sha256").hex()
        run = ModelRun(scope=key)
        status = "processed"
        try:
            reply, new_context = answer_message(message, ReaderActions(dsn, profile), context, key, run)
        except (ModelUnavailable, TurnLimit, psycopg.Error, ValueError) as error:
            logger.warning("whatsapp processing failed (%s)", type(error).__name__)
            status, reply, new_context = "failed", "Khabri could not finish this request. Please try again.", None
        finally:
            trace = run.finish()

        # Keep message IDs for deduplication without accumulating chat transcripts.
        conn.execute("""
            UPDATE ie_mock.whatsapp_messages_v3
            SET reply=NULL, context_token=CASE WHEN %s THEN NULL ELSE context_token END
            WHERE reader_id=%s AND (reply IS NOT NULL OR context_token IS NOT NULL)
        """, (new_context is not None, reader_id))
        conn.execute("""
            UPDATE ie_mock.whatsapp_messages_v3
            SET processed_at=clock_timestamp(), status=%s, reply=%s, context_token=%s,
                tools=%s, model_calls=%s WHERE message_sid=%s
        """, (status, reply, new_context, [t["name"] for t in trace["tools"]], trace["model_calls"], message.sid))
    logger.info("whatsapp %s", status)
    return reply


def receive_whatsapp(dsn, message: IncomingMessage, tasks: BackgroundTasks):
    # Commit the receipt before any model call or write, including concurrent retries.
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as conn:
        profile = whatsapp_profile(conn, message.phone)
        if not profile:
            logger.info("whatsapp unlinked sender")
            return Response(status_code=204)
        reader_id = profile["reader_id"]
        receipt = conn.execute("""
            INSERT INTO ie_mock.whatsapp_messages_v3 (message_sid, reader_id) VALUES (%s,%s)
            ON CONFLICT (message_sid) DO NOTHING RETURNING message_sid
        """, (message.sid, reader_id)).fetchone()
        if not receipt:
            logger.info("whatsapp duplicate")
            return Response(status_code=204)

    # The guided trial restricts outbound content. Finish quick diagnostics
    # inline, but acknowledge before waiting on a model in preview mode.
    twiml = getenv("TWILIO_REPLY_MODE", "preview") == "twiml"
    diagnostic = not message.forwarded and message.text.casefold() in ("ping", "profile")
    if not twiml and not diagnostic:
        tasks.add_task(process_message, dsn, message, reader_id)
        return Response(status_code=204)

    # Only for a sender that explicitly supports free-form TwiML replies.
    reply = process_message(dsn, message, reader_id)
    if not twiml or not reply:
        return Response(status_code=204)
    response = MessagingResponse()
    response.message(reply if len(reply) <= 1600 else "That answer is too long for one message. Please narrow the request.")
    return Response(str(response), media_type="application/xml")
