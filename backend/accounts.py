"""Store username-only credentials and sessions in the private reader schema."""

from hashlib import scrypt, sha256
from hmac import compare_digest
import re
from secrets import token_bytes, token_urlsafe

from fastapi import HTTPException
import psycopg
from psycopg.rows import dict_row

GUEST_READER = "demo-web"
SESSION_COOKIE = "khabri_session"
SESSION_SECONDS = 7 * 24 * 60 * 60
READING_LEVELS = {"Simple": "simple", "Standard": "standard", "Professional": "professional"}
LEVEL_NAMES = {stored: shown for shown, stored in READING_LEVELS.items()}

_PROFILE_FIELDS = """r.reader_id, r.reading_level, r.briefing_minutes,
    r.briefing_story_count, r.briefing_local_time, r.topics,
    ARRAY(SELECT t.name FROM ie_mock.reader_tags_v3 p JOIN ie_mock.tags_v3 t USING (tag)
          WHERE p.reader_id = r.reader_id ORDER BY t.name) AS subjects"""


def password_digest(password, salt):
    return scrypt(password.encode(), salt=salt, n=32768, r=8, p=3, dklen=32, maxmem=64 * 1024 * 1024)


def session_digest(token):
    return sha256(token.encode()).digest()


def register_reader(connection, username, password):
    if not re.fullmatch(r"[a-z0-9_\-]{3,40}", username):
        raise HTTPException(422, "Use 3–40 letters, numbers, underscores or hyphens for your username.")
    created = connection.execute(
        """
        INSERT INTO ie_mock.readers_v3 (reader_id, channel, reading_level, briefing_minutes, briefing_local_time)
        VALUES (%s, 'web', 'standard', 5, '08:00')
        ON CONFLICT DO NOTHING RETURNING reader_id
        """,
        (username,),
    ).fetchone()
    if created is None:
        raise HTTPException(409, "That username is taken. Choose a different username.")
    if len(password) < 8:
        raise HTTPException(422, "Choose a password with at least 8 characters.")
    salt = token_bytes(16)
    connection.execute(
        "INSERT INTO ie_mock.reader_credentials_v3 (reader_id, salt, password_digest) VALUES (%s, %s, %s)",
        (username, salt, password_digest(password, salt)),
    )


def check_password(connection, username, password):
    record = connection.execute(
        """
        SELECT salt, password_digest,
               CASE WHEN last_failed_at > now() - interval '5 minutes' THEN failed_attempts ELSE 0 END AS recent_failures
        FROM ie_mock.reader_credentials_v3 WHERE reader_id = %s FOR UPDATE
        """,
        (username,),
    ).fetchone()
    if record is None:
        return False
    if record["recent_failures"] >= 5:
        raise HTTPException(429, "Too many attempts for this username. Try again in a few minutes.")
    valid = compare_digest(password_digest(password, record["salt"]), record["password_digest"])
    connection.execute(
        "UPDATE ie_mock.reader_credentials_v3 SET failed_attempts = %s, last_failed_at = CASE WHEN %s THEN NULL ELSE now() END "
        "WHERE reader_id = %s",
        (0 if valid else record["recent_failures"] + 1, valid, username),
    )
    return valid


def begin_session(database_url, username, password, *, signup=False, previous_token=None):
    username = username.strip().lower()
    with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10) as connection:
        if signup:
            register_reader(connection, username, password)
        elif not check_password(connection, username, password):
            connection.commit()
            raise HTTPException(401, "Incorrect username or password.")
        # Clean up expired sessions during sign-in and rotate this browser's token.
        connection.execute(
            "DELETE FROM ie_mock.reader_sessions_v3 WHERE expires_at <= now() OR token_digest = %s",
            (session_digest(previous_token) if previous_token else None,),
        )
        token = token_urlsafe(32)
        connection.execute(
            "INSERT INTO ie_mock.reader_sessions_v3 (token_digest, reader_id, expires_at) "
            "VALUES (%s, %s, now() + make_interval(secs => %s))",
            (session_digest(token), username, SESSION_SECONDS),
        )
        profile = connection.execute(
            f"SELECT {_PROFILE_FIELDS} FROM ie_mock.readers_v3 r WHERE r.reader_id = %s", (username,),
        ).fetchone()
    return token, profile


def get_signed_in_profile(database_url, token):
    with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10) as connection:
        return connection.execute(
            f"""
            SELECT {_PROFILE_FIELDS}
            FROM ie_mock.reader_sessions_v3 s JOIN ie_mock.readers_v3 r USING (reader_id)
            WHERE s.token_digest = %s AND s.expires_at > now()
            """,
            (session_digest(token),),
        ).fetchone()


def whatsapp_profile(connection, phone):
    """Use only the signed sender's WhatsApp account. Keep contact details out of the profile."""
    return connection.execute(
        f"SELECT {_PROFILE_FIELDS} FROM ie_mock.readers_v3 r "
        "WHERE r.channel = 'whatsapp' AND r.whatsapp_phone = %s", (phone,),
    ).fetchone()


def end_session(database_url, token):
    with psycopg.connect(database_url, connect_timeout=10) as connection:
        connection.execute(
            "DELETE FROM ie_mock.reader_sessions_v3 WHERE token_digest = %s", (session_digest(token),),
        )


def guest_profile(database_url):
    with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10) as connection:
        profile = connection.execute(
            f"SELECT {_PROFILE_FIELDS} FROM ie_mock.readers_v3 r WHERE r.reader_id = %s", (GUEST_READER,),
        ).fetchone()
    if not profile:
        raise HTTPException(503, "The guest profile is unavailable.")
    return profile


def public_profile(profile):
    count = profile["briefing_story_count"]
    topics = profile["topics"]
    return {
        "username": profile["reader_id"],
        "guest": profile["reader_id"] == GUEST_READER,
        "preferences": None if topics is None else {
            "topics": topics,
            "subjects": profile["subjects"],
            "lengthMode": "stories" if count is not None else "time",
            "minutes": profile["briefing_minutes"],
            "storyCount": count if count is not None else 5,
            "level": LEVEL_NAMES[profile["reading_level"]],
            "time": profile["briefing_local_time"].isoformat(timespec="minutes"),
        },
    }
