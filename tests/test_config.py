from unittest.mock import AsyncMock, MagicMock

import pytest
from botkit.schema import SchemaTooNew

from bot.config import Config, normalize_dow, normalize_tz


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("sat", "sat"),
        (" Sat ", "sat"),
        ("daily", "*"),
        ("all", "*"),
        ("*", "*"),
        ("mon,thu", "mon,thu"),
        ("mon, thu", "mon,thu"),
        ("MON-FRI", "mon-fri"),
        ("fri-mon", "fri-mon"),
    ],
)
def test_normalize_dow(raw, expected):
    assert normalize_dow(raw) == expected


@pytest.mark.parametrize("raw", ["", "saturday", "mon-xyz", "mon-wed,fri", ",", "1"])
def test_normalize_dow_rejects(raw):
    with pytest.raises(ValueError):
        normalize_dow(raw)


def test_report_dow_from_env_is_normalized(monkeypatch):
    # 'daily' used to be stored as-is and then never matched a report day.
    monkeypatch.setenv("REPORT_DOW", "daily")
    assert Config.from_env().report_dow == "*"


def test_a_wrong_report_dow_is_the_default_and_is_named(monkeypatch):
    monkeypatch.setenv("REPORT_DOW", "mon-wed,fri")
    config = Config.from_env()
    assert config.report_dow == "sat" and [(x.name, x.used) for x in config.wrong] == [("REPORT_DOW", "sat")]


@pytest.mark.parametrize("raw", ["me", "@me", "12 34"])
def test_a_wrong_owner_stops_the_start(monkeypatch, raw):
    """Taken for empty, it would hand the bot to the first stranger."""
    monkeypatch.setenv("ADMIN_CHAT_ID", raw)
    with pytest.raises(RuntimeError, match="ADMIN_CHAT_ID"):
        Config.from_env()


def test_missing_required_variable(monkeypatch):
    monkeypatch.delenv("BOT_TOKEN")
    with pytest.raises(RuntimeError, match="BOT_TOKEN"):
        Config.from_env()


def test_defaults(monkeypatch):
    for name in (
        "LINKEDIN_STALE_DAYS", "REPORT_HOUR", "REPORT_HOUR_UTC", "REPORT_MINUTE", "REPORT_DOW", "REPORT_TZ", "TIMEZONE",
        "DB_PATH",
    ):
        monkeypatch.delenv(name, raising=False)
    config = Config.from_env()
    # The zone follows the chat language: Russian (the default) — Moscow.
    assert (config.report_hour, config.report_minute, config.report_dow, config.report_tz) == (
        8, 0, "sat", "Europe/Moscow",
    )
    assert config.linkedin_stale_days == 7 and config.db_path == "data/followers.db"
    assert config.quiet_if_no_change is False


@pytest.mark.parametrize(
    ("name", "value", "used"),
    [("REPORT_HOUR", "25", 8), ("REPORT_MINUTE", "60", 0), ("LINKEDIN_STALE_DAYS", "0", 7), ("REPORT_HOUR", "eight", 8),
     ("COMMENTS_DAILY_LIMIT", "-1", 300), ("COMMENTS_CHAT_ID", "@group", None)],
)
def test_a_wrong_number_is_the_default_and_is_named(monkeypatch, name, value, used):
    monkeypatch.setenv(name, value)
    config = Config.from_env()
    assert getattr(config, name.lower()) == used
    [wrong] = config.wrong
    assert wrong.name == name and wrong.used == ("" if used is None else str(used))


def test_empty_whole_number_variables_mean_the_default(monkeypatch):
    # Every optional variable in .env.example is left empty; these used to crash int("").
    for name in ("REPORT_HOUR", "REPORT_MINUTE", "LINKEDIN_STALE_DAYS", "COMMENTS_DAILY_LIMIT", "INBOX_DAILY_LIMIT"):
        monkeypatch.setenv(name, "")
    config = Config.from_env()
    assert (config.report_hour, config.report_minute, config.linkedin_stale_days) == (8, 0, 7)
    assert config.comments_daily_limit == 300 and config.inbox_daily_limit == 100
    monkeypatch.setenv("COMMENTS_DAILY_LIMIT", "0")
    monkeypatch.setenv("INBOX_DAILY_LIMIT", "0")
    assert Config.from_env().comments_daily_limit == 0 and Config.from_env().inbox_daily_limit == 0


def test_report_hour_under_its_old_name(monkeypatch):
    monkeypatch.delenv("REPORT_HOUR")
    monkeypatch.setenv("REPORT_HOUR_UTC", "6")
    assert Config.from_env().report_hour == 6


@pytest.mark.parametrize(("lang", "zone"), [("", "Europe/Moscow"), ("ru", "Europe/Moscow"), ("en", "UTC")])
def test_default_zone_follows_the_language(monkeypatch, lang, zone):
    monkeypatch.setenv("REPORT_TZ", "")
    monkeypatch.setenv("BOT_LANG", lang)
    assert Config.from_env().report_tz == zone


def test_timezone_wins_and_report_tz_is_its_alias(monkeypatch):
    monkeypatch.setenv("BOT_LANG", "en")
    monkeypatch.setenv("REPORT_TZ", "Asia/Almaty")             # the name before 1.5.0 still works
    assert Config.from_env().report_tz == "Asia/Almaty"
    monkeypatch.setenv("TIMEZONE", "europe/berlin")
    assert Config.from_env().report_tz == "Europe/Berlin"
    monkeypatch.setenv("TIMEZONE", "Mars/Olympus")
    config = Config.from_env()
    assert config.report_tz == "UTC" and [x.name for x in config.wrong] == ["TIMEZONE"]


@pytest.mark.parametrize(("raw", "expected"), [("europe/moscow", "Europe/Moscow"), (" UTC ", "UTC")])
def test_report_tz_is_normalized(monkeypatch, raw, expected):
    monkeypatch.setenv("REPORT_TZ", raw)
    assert Config.from_env().report_tz == expected


@pytest.mark.parametrize("raw", ["Mars/Olympus", "MSK", "Europe", "../etc/passwd"])
def test_a_wrong_zone_is_the_default_and_is_named(monkeypatch, raw):
    monkeypatch.setenv("REPORT_TZ", raw)
    config = Config.from_env()
    assert config.report_tz == "Europe/Moscow" and [x.name for x in config.wrong] == ["REPORT_TZ"]
    with pytest.raises(ValueError):
        normalize_tz(raw)


def test_platforms_are_optional(monkeypatch):
    for name in ("TELEGRAM_CHANNEL_ID", "YOUTUBE_API_KEY", "LINKEDIN_PROFILE_URL"):
        monkeypatch.setenv(name, "")
    config = Config.from_env()
    assert config.enabled_platforms == []
    assert config.site_ingest_url is None              # no author's site as a default

    monkeypatch.setenv("YOUTUBE_API_KEY", "key")       # channel id is still set by conftest
    monkeypatch.setenv("LINKEDIN_PROFILE_URL", "https://www.linkedin.com/in/x/")
    assert Config.from_env().enabled_platforms == ["youtube", "linkedin"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://hc-ping.com/abc", "https://hc-ping.com/abc"),
        # The whole line as TofsDevOps shows it under ⏰ Контроль задач:
        ("&& curl -fsS https://tofs.example/api/heartbeat/s3cr3t/socialtracker",
         "https://tofs.example/api/heartbeat/s3cr3t/socialtracker"),
        ("'https://hc-ping.com/abc'", "https://hc-ping.com/abc"),
        ("", None),
        ("not a url", None),
    ],
)
def test_healthcheck_url_is_extracted(monkeypatch, raw, expected):
    monkeypatch.setenv("HEALTHCHECK_URL", raw)
    assert Config.from_env().healthcheck_url == expected


def test_security_mail_settings(monkeypatch):
    config = Config.from_env()
    assert config.security_mail_url is None and config.security_mail_token is None
    monkeypatch.setenv("SECURITY_MAIL_URL", "https://socialbot-mail.example.workers.dev/")
    monkeypatch.setenv("SECURITY_MAIL_TOKEN", "t")
    assert Config.from_env().security_mail_url == "https://socialbot-mail.example.workers.dev"


def test_admin_chat_id_is_optional(monkeypatch):
    # The first /start claims the bot; the variable only pins the owner.
    monkeypatch.delenv("ADMIN_CHAT_ID")
    assert Config.from_env().admin_chat_id is None
    monkeypatch.setenv("ADMIN_CHAT_ID", " 42 ")
    assert Config.from_env().admin_chat_id == 42
    monkeypatch.setenv("ADMIN_CHAT_ID", "me")
    with pytest.raises(RuntimeError, match="ADMIN_CHAT_ID"):
        Config.from_env()


@pytest.mark.parametrize("raw", ["your_telegram_bot_token", "123456", "123456: abc", "abc:def"])
def test_a_placeholder_token_stops_with_what_to_do(monkeypatch, raw):
    monkeypatch.setenv("BOT_TOKEN", raw)
    with pytest.raises(RuntimeError, match="not a bot token yet") as error:
        Config.from_env()
    assert raw not in str(error.value) or raw == "123456"     # the value itself is never repeated


def test_a_real_looking_token_passes(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", " 123456:ABC-def_ghi ")
    assert Config.from_env().bot_token == "123456:ABC-def_ghi"


def test_main_stops_with_one_readable_line(monkeypatch, caplog):
    """A wrong setting ends the start with one log line, no traceback; a token
    Telegram refuses is not printed (python-telegram-bot puts it in its error)."""
    from telegram.error import InvalidToken

    from bot import main

    monkeypatch.setattr(main, "setup_logging", lambda *args, **kwargs: None)       # it would take caplog's place
    monkeypatch.setenv("BOT_TOKEN", "your_telegram_bot_token")
    with pytest.raises(SystemExit) as stop:
        main.main()
    assert stop.value.code == 1 and "not a bot token yet" in caplog.text

    secret = "123456:REAL-TOKEN-WITH-A-TYPO"
    monkeypatch.setenv("BOT_TOKEN", secret)

    class App:
        def run_polling(self, **kwargs):
            raise InvalidToken(f"The token `{secret}` was rejected by the server.")

    monkeypatch.setattr(main, "build_application", lambda config, db: App())
    monkeypatch.setattr(main, "Database", lambda path: object())
    caplog.clear()
    with pytest.raises(SystemExit) as stop:
        main.main()
    assert stop.value.code == 1
    assert "Telegram refused BOT_TOKEN" in caplog.text and secret not in caplog.text

    class Newer:
        def run_polling(self, **kwargs):
            raise SchemaTooNew(9, 2)

    monkeypatch.setattr(main, "build_application", lambda config, db: Newer())
    caplog.clear()
    with pytest.raises(SystemExit) as stop:
        main.main()
    assert stop.value.code == 1 and "Traceback" not in caplog.text and "9" in caplog.text


async def test_the_stop_says_the_version_and_lets_go_of_the_scheduler_and_health(caplog):
    """On the way out the bot names its version in the log, stops the scheduler
    without waiting for a running job, and closes the /health server; when
    neither was started there is nothing to stop and no error."""
    from bot import __version__, main

    app = MagicMock(bot_data={"scheduler": MagicMock(), "health": AsyncMock()})
    with caplog.at_level("INFO", logger="bot.main"):
        await main._post_shutdown(app)
    assert f"Bot stopping: SocialTracker {__version__}" in caplog.text
    app.bot_data["scheduler"].shutdown.assert_called_once_with(wait=False)
    app.bot_data["health"].cleanup.assert_awaited_once()
    await main._post_shutdown(MagicMock(bot_data={}))


@pytest.mark.parametrize("raw, watch, quiet, wrong", [
    ("", True, False, []), ("1", True, True, []), ("0", False, False, []),
    ("true", True, False, ["QUIET_IF_NO_CHANGE", "UPDATE_WATCH"])])
def test_a_switch_is_one_or_zero_and_anything_else_is_named(monkeypatch, raw, watch, quiet, wrong):
    monkeypatch.setenv("UPDATE_WATCH", raw)
    monkeypatch.setenv("QUIET_IF_NO_CHANGE", raw)
    config = Config.from_env()
    assert (config.update_watch, config.quiet_if_no_change) == (watch, quiet)
    assert sorted(x.name for x in config.wrong) == wrong


@pytest.mark.parametrize("raw, url, wrong", [
    ("", None, []), ("curl https://hc-ping.com/1", "https://hc-ping.com/1", []), ("hc-ping.com/1", None, ["HEALTHCHECK_URL"])])
def test_a_watchdog_address_that_is_no_link_is_named(monkeypatch, raw, url, wrong):
    monkeypatch.setenv("HEALTHCHECK_URL", raw)
    config = Config.from_env()
    assert config.healthcheck_url == url and [x.name for x in config.wrong] == wrong


def test_a_wrong_value_under_the_older_name_is_named_by_it(monkeypatch):
    monkeypatch.delenv("REPORT_HOUR", raising=False)
    monkeypatch.setenv("REPORT_HOUR_UTC", "25")
    config = Config.from_env()
    assert config.report_hour == 8 and [x.name for x in config.wrong] == ["REPORT_HOUR_UTC"]
