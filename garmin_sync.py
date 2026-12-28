#!/usr/bin/env python3
"""Copies your Garmin Connect data into PostgreSQL, with Garmin's Personal API.

How it works: every GARMIN_SYNC_INTERVAL seconds it exchanges the API key for a bearer token (valid
24 hours) and, for each dataset in DATASETS (activities, daily steps, sleep, weight), asks for what is
new since the newest row it has (minus a week, so late edits are picked up) and upserts it. The first
run has nothing yet and goes back GARMIN_HISTORY_DAYS. Activities are also kept whole as JSON (raw),
so a column can be added later without fetching again; new columns are added to existing tables.

The key expires after at most a year. A rejected key is logged and retried each interval; make a new
one on connect.garmin.com (Settings, Personal API Key) and put it in .env.

Standard library plus psycopg only.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

BASE_URL = os.environ.get("GARMIN_PERSONAL_API_BASE_URL", "https://personal.connectapi.garmin.com")
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
SEARCH_PATH = "/activitylist-service/activities/search/activities"
PAGE_SIZE = 100
TIMEOUT = 30
OVERLAP_DAYS = 7
# Steps and sleep refuse a range of more than about a month; a day is one row, so 27 days it is.
CHUNK_DAYS = 27
# Between requests of a backfill, so a first sync of years is not a burst. Garmin still answers 429
# (too many requests) now and then: wait as long as it asks, a few times, then leave the rest to the
# next round; what was fetched is already saved, so the next round continues from there.
PAUSE = 0.5
RETRIES = 4
DEFAULT_WAIT = 60
READ_ONLY_ROLE = "grafana_ro"


class ApiError(Exception):
    """An HTTP error from Garmin; the message has the path and status, never the key."""

    def __init__(self, status, path):
        super().__init__("HTTP %s from %s" % (status, path))
        self.status = status


def call(method, path, headers, params=None):
    url = BASE_URL + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, method=method, headers=headers)
    for attempt in range(RETRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == RETRIES:
                raise ApiError(error.code, path) from None
            wait = error.headers.get("Retry-After", "")
            time.sleep(int(wait) if wait.isdigit() else DEFAULT_WAIT)


def bearer_token(api_key):
    return call("POST", TOKEN_PATH, {"Accept": "*/*", "Authorization": "ApiKey " + api_key}).strip()


def get_json(token, path, params=None):
    headers = {"Accept": "application/json", "Authorization": "Bearer " + token}
    return json.loads(call("GET", path, headers, params) or "null")


def milliseconds(value):
    """Garmin's epoch milliseconds as an ISO time in UTC."""
    if not value:
        return None
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()


def days(start, end, size=CHUNK_DAYS):
    """(first, last) pairs of at most `size` days each, from start to end, both included."""
    while start <= end:
        last = min(start + timedelta(days=size - 1), end)
        yield start, last
        start = last + timedelta(days=1)


# --- activities ----------------------------------------------------------------------------------

def activity_row(activity):
    """The columns of one activity, or None when it has no id or start time."""
    if "activityId" not in activity or not activity.get("startTimeGMT"):
        return None
    kind = activity.get("activityType") or {}
    return {
        "id": activity["activityId"],
        # "2026-12-01 07:15:03", in UTC; the local one is for grouping by your own day
        "started": activity["startTimeGMT"].replace(" ", "T") + "+00:00",
        "started_local": activity.get("startTimeLocal"),
        "type": kind.get("typeKey"),
        "name": activity.get("activityName"),
        "distance_m": activity.get("distance"),
        "duration_s": activity.get("duration"),
        "moving_s": activity.get("movingDuration"),
        "avg_hr": activity.get("averageHR"),
        "max_hr": activity.get("maxHR"),
        "avg_speed_ms": activity.get("averageSpeed"),
        "elevation_gain_m": activity.get("elevationGain"),
        "elevation_loss_m": activity.get("elevationLoss"),
        "calories": activity.get("calories"),
        "cadence_spm": activity.get("averageRunningCadenceInStepsPerMinute"),
        "stride_cm": activity.get("avgStrideLength"),
        "aerobic_te": activity.get("aerobicTrainingEffect"),
        "vo2max": activity.get("vO2MaxValue"),
        "raw": json.dumps(activity),
    }


def fetch_activities(token, start, end):
    """The activities from start to end, a list per page."""
    offset = 0
    while True:
        params = {"start": offset, "limit": PAGE_SIZE, "startDate": start.isoformat(),
                  "endDate": (end + timedelta(days=1)).isoformat()}
        page = get_json(token, SEARCH_PATH, params) or []
        if isinstance(page, dict):
            page = page.get("activities", [])
        yield [row for row in map(activity_row, page) if row is not None]
        if len(page) < PAGE_SIZE:
            return
        offset += PAGE_SIZE


# --- days: steps, sleep, weight -----------------------------------------------------------------

def steps_rows(items):
    return [{"day": i["calendarDate"], "steps": i.get("totalSteps"), "distance_m": i.get("totalDistance"),
             "step_goal": i.get("stepGoal")} for i in items or [] if i.get("calendarDate")]


def sleep_rows(items):
    return [{
        "day": i["calendarDate"],
        "sleep_s": i.get("sleepTimeSeconds"),
        "deep_s": i.get("deepSleepSeconds"),
        "light_s": i.get("lightSleepSeconds"),
        "rem_s": i.get("remSleepSeconds"),
        "awake_s": i.get("awakeSleepSeconds"),
        "nap_s": i.get("napTimeSeconds"),
        "fell_asleep": milliseconds(i.get("sleepStartTimestampGMT")),
        "woke_up": milliseconds(i.get("sleepEndTimestampGMT")),
        "avg_respiration": i.get("averageRespirationValue"),
    } for i in items or [] if i.get("calendarDate")]


def weight_rows(data):
    rows = []
    for item in (data or {}).get("dailyWeightSummaries") or []:
        latest = item.get("latestWeight") or {}
        if item.get("summaryDate") and latest.get("weight"):
            # Garmin gives grams
            rows.append({"day": item["summaryDate"], "weight_kg": latest["weight"] / 1000.0,
                         "bmi": latest.get("bmi")})
    return rows


def fetch_steps(token, start, end):
    return steps_rows(get_json(token, "/usersummary-service/stats/steps/daily/%s/%s" % (start, end)))


def fetch_sleep(token, start, end):
    params = {"startDate": start.isoformat(), "endDate": end.isoformat()}
    return sleep_rows(get_json(token, "/sleep-service/sleep/dailySleepSummariesByDate", params))


def fetch_weight(token, start, end):
    params = {"includeAll": "true"}
    return weight_rows(get_json(token, "/weight-service/weight/range/%s/%s" % (start, end), params))


def fetch_days(fetch, size):
    """Wraps a one-range fetch into one that goes through the range in chunks, a list per chunk."""
    def chunked(token, start, end):
        for first, last in days(start, end, size):
            yield fetch(token, first, last)
            time.sleep(PAUSE)
    return chunked


# One entry per table: its key column, the other columns (added to an existing table when missing)
# and how to fetch rows for a range of days. Names and types are constants, never user input.
DATASETS = [
    {"table": "activities", "key": ("id", "bigint"), "fetch": fetch_activities, "columns": [
        ("started", "timestamptz"), ("started_local", "timestamp"), ("type", "text"), ("name", "text"),
        ("distance_m", "double precision"), ("duration_s", "double precision"),
        ("moving_s", "double precision"), ("avg_hr", "double precision"), ("max_hr", "double precision"),
        ("avg_speed_ms", "double precision"), ("elevation_gain_m", "double precision"),
        ("elevation_loss_m", "double precision"), ("calories", "double precision"),
        ("cadence_spm", "double precision"), ("stride_cm", "double precision"),
        ("aerobic_te", "double precision"), ("vo2max", "double precision"), ("raw", "jsonb")]},
    {"table": "daily_steps", "key": ("day", "date"), "fetch": fetch_days(fetch_steps, CHUNK_DAYS), "columns": [
        ("steps", "integer"), ("distance_m", "integer"), ("step_goal", "integer")]},
    {"table": "sleep", "key": ("day", "date"), "fetch": fetch_days(fetch_sleep, CHUNK_DAYS), "columns": [
        ("sleep_s", "integer"), ("deep_s", "integer"), ("light_s", "integer"), ("rem_s", "integer"),
        ("awake_s", "integer"), ("nap_s", "integer"), ("fell_asleep", "timestamptz"),
        ("woke_up", "timestamptz"), ("avg_respiration", "double precision")]},
    # Garmin keeps only recent weigh-ins here; a year at once is accepted.
    {"table": "weight", "key": ("day", "date"), "fetch": fetch_days(fetch_weight, 365), "columns": [
        ("weight_kg", "double precision"), ("bmi", "double precision")]},
]


def create_statements(dataset):
    key, kind = dataset["key"]
    yield "CREATE TABLE IF NOT EXISTS %s (%s %s PRIMARY KEY)" % (dataset["table"], key, kind)
    for name, kind in dataset["columns"]:
        yield "ALTER TABLE %s ADD COLUMN IF NOT EXISTS %s %s" % (dataset["table"], name, kind)


def upsert_statement(dataset):
    key = dataset["key"][0]
    names = [key] + [name for name, _ in dataset["columns"]]
    return "INSERT INTO %s (%s) VALUES (%s) ON CONFLICT (%s) DO UPDATE SET %s" % (
        dataset["table"], ", ".join(names), ", ".join("%%(%s)s" % n for n in names), key,
        ", ".join("%s = EXCLUDED.%s" % (n, n) for n in names[1:]))


def first_day(latest, today, history_days):
    """Where to start asking: a week before the newest row we have, else the whole history."""
    if latest is None:
        return today - timedelta(days=history_days)
    return latest - timedelta(days=OVERLAP_DAYS)


def ensure_schema(conn, password):
    """The tables, and a read-only login for Grafana."""
    from psycopg import sql
    with conn.cursor() as cur:
        for dataset in DATASETS:
            for statement in create_statements(dataset):
                cur.execute(statement)
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READ_ONLY_ROLE,))
        verb = "ALTER" if cur.fetchone() else "CREATE"
        cur.execute(sql.SQL(verb + " ROLE {} LOGIN PASSWORD {}").format(
            sql.Identifier(READ_ONLY_ROLE), sql.Literal(password)))
        cur.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(
            sql.Identifier(READ_ONLY_ROLE)))
    conn.commit()


def newest(cur, dataset):
    key = dataset["key"][0]
    cur.execute("SELECT max(%s) FROM %s" % ("started" if key == "id" else key, dataset["table"]))
    latest = cur.fetchone()[0]
    return latest.date() if isinstance(latest, datetime) else latest


def sync_dataset(conn, token, dataset, today, history_days):
    with conn.cursor() as cur:
        start = first_day(newest(cur, dataset), today, history_days)
        statement = upsert_statement(dataset)
        count = 0
        for batch in dataset["fetch"](token, start, today):
            for row in batch:
                cur.execute(statement, row)
            conn.commit()
            count += len(batch)
    return count


def sync_once(conn, api_key, history_days):
    """Every dataset; one that fails for another reason than the key does not stop the others."""
    token = bearer_token(api_key)
    today = date.today()
    for dataset in DATASETS:
        try:
            count = sync_dataset(conn, token, dataset, today, history_days)
            print("Garmin sync: %s: %d rows" % (dataset["table"], count), flush=True)
        except ApiError as error:
            if error.status in (401, 403):
                raise
            conn.rollback()
            print("Garmin sync: %s: %s, the rest follows next round" % (dataset["table"], error), flush=True)


def main():
    import psycopg
    api_key = os.environ["GARMIN_PERSONAL_API_KEY"]
    password = os.environ["POSTGRES_PASSWORD"]
    interval = int(os.environ.get("GARMIN_SYNC_INTERVAL", "3600"))
    history_days = int(os.environ.get("GARMIN_HISTORY_DAYS", "1825"))
    while True:
        try:
            with psycopg.connect(host=os.environ.get("GARMIN_DB_HOST", "db"),
                                 dbname=os.environ.get("GARMIN_DB_NAME", "garmin"),
                                 user=os.environ.get("GARMIN_DB_USER", "garmin"), password=password) as conn:
                ensure_schema(conn, password)
                sync_once(conn, api_key, history_days)
        except ApiError as error:
            hint = " (key expired or rejected: make a new one)" if error.status in (401, 403) else ""
            print("Garmin sync: %s%s" % (error, hint), flush=True)
        except (OSError, ValueError, psycopg.Error) as error:
            print("Garmin sync: %s" % type(error).__name__, flush=True)
        time.sleep(interval)


if __name__ == "__main__":
    sys.exit(main())
