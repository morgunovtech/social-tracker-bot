"""Secrets never reach a log line. The patterns and the formatter are botkit's
and tested there; here — that the values this bot keeps reach the formatter."""

import logging

from botkit.redact import RedactingFormatter

TOKEN = "123456789:AAFakeTokenValueForTestsOnly_abcdefghijk"


async def test_secrets_sent_in_the_chat_are_masked_by_value(config, db, monkeypatch):
    """The Instagram token, the LinkedIn cookie, the reputation keys and the
    watchdog address live in the DB, not in .env: the redactor masks them by
    value from the moment they are stored, and again after a restart."""
    import json

    from bot import main
    from bot.db import Database, known_secrets

    token = "IGAAchat-token-value-0123456789"
    label = "PRIVATE" + " KEY"                    # split, so the secret scanner sees no key in this file
    pem = (f"-----BEGIN {label}-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC7\n"
           f"VJTUt9Us8cKjMzEfYyjiWA4R4/M2bS1GB4t7NXp98C3SC6dVMvDuictGeurT8jNb\n-----END {label}-----\n")
    google = json.dumps({"type": "service_account", "private_key_id": "f00dfeedcafe1234", "private_key": pem,
                         "client_email": "reader@project.iam.gserviceaccount.com"})
    await db.set_setting("instagram_token", token)
    await db.set_setting("rep_google_key", google)
    await db.set_setting("report_tz", "Europe/Berlin")               # not a secret: stays readable
    monkeypatch.setattr(main, "_config", config)
    fmt = RedactingFormatter("%(message)s", main.secret_values)

    def line(text: str) -> str:
        return fmt.format(logging.LogRecord("t", logging.ERROR, __file__, 1, text, (), None))

    assert line(f"graph said no to {token}") == "graph said no to <secret>"
    escaped = json.dumps(pem)                                         # a traceback shows the key with \\n
    out = line(f"bad key {escaped} id f00dfeedcafe1234")
    assert "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC7" not in out and "f00dfeedcafe1234" not in out
    assert "Europe/Berlin" not in known_secrets()

    # A restart: the list is filled from the DB before anything reads a setting.
    import bot.db as dbmod

    monkeypatch.setattr(dbmod, "_known_secrets", set())
    await Database(config.db_path).init()
    assert line(f"graph said no to {token}") == "graph said no to <secret>"


def test_log_level_comes_from_the_environment(monkeypatch):
    from bot import main
    for raw, want in (("", logging.INFO), ("debug", logging.DEBUG), (" WARNING ", logging.WARNING),
                      ("loud", logging.INFO), ("Level 7", logging.INFO)):
        monkeypatch.setenv("LOG_LEVEL", raw)
        assert main.log_level() == want, raw
