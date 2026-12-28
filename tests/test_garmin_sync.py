"""The pure parts of garmin_sync: row mapping, paging, where to start, the token request."""
from datetime import date

import garmin_sync


def test_activity_row_maps_the_columns():
    row = garmin_sync.activity_row({
        "activityId": 42, "startTimeGMT": "2026-12-01 07:15:03", "activityName": "Morning run",
        "activityType": {"typeKey": "running"}, "distance": 10000.0, "duration": 3000.0,
        "averageHR": 150.0, "maxHR": 170.0, "averageSpeed": 3.33, "elevationGain": 40.0, "calories": 700.0,
        "startTimeLocal": "2026-12-01 08:15:03", "averageRunningCadenceInStepsPerMinute": 165.0,
        "avgStrideLength": 91.6, "aerobicTrainingEffect": 2.7, "vO2MaxValue": 49.0,
    })
    assert row["id"] == 42
    assert row["started"] == "2026-12-01T07:15:03+00:00"
    assert row["type"] == "running" and row["avg_hr"] == 150.0 and row["distance_m"] == 10000.0
    assert row["started_local"] == "2026-12-01 08:15:03" and row["cadence_spm"] == 165.0
    assert row["stride_cm"] == 91.6 and row["aerobic_te"] == 2.7 and row["vo2max"] == 49.0
    assert '"activityId": 42' in row["raw"]


def test_activity_row_skips_what_has_no_id_or_start():
    assert garmin_sync.activity_row({"startTimeGMT": "2026-12-01 07:15:03"}) is None
    assert garmin_sync.activity_row({"activityId": 1}) is None


def test_activity_row_tolerates_missing_numbers():
    row = garmin_sync.activity_row({"activityId": 1, "startTimeGMT": "2026-12-01 07:15:03"})
    assert row["type"] is None and row["avg_hr"] is None


def test_first_day_goes_back_a_week_or_the_whole_history():
    today = date(2026, 12, 21)
    assert garmin_sync.first_day(date(2026, 12, 10), today, 3650) == date(2026, 12, 3)
    assert garmin_sync.first_day(None, today, 30) == date(2026, 11, 21)


def test_fetch_activities_pages_until_a_short_page(monkeypatch):
    size = garmin_sync.PAGE_SIZE
    pages = [[{"activityId": i, "startTimeGMT": "2026-12-01 07:00:00"} for i in range(size)],
             [{"activityId": 999, "startTimeGMT": "2026-12-01 07:00:00"}]]
    seen = []

    def get_json(token, path, params=None):
        seen.append(params["start"])
        return pages[len(seen) - 1]

    monkeypatch.setattr(garmin_sync, "get_json", get_json)
    batches = garmin_sync.fetch_activities("token", date(2026, 1, 1), date(2026, 12, 21))
    found = [row for batch in batches for row in batch]
    assert len(found) == size + 1
    assert seen == [0, size]


def test_fetch_activities_of_nothing_is_empty(monkeypatch):
    monkeypatch.setattr(garmin_sync, "get_json", lambda *args, **kwargs: None)
    assert list(garmin_sync.fetch_activities("token", date(2026, 1, 1), date(2026, 1, 2))) == [[]]


def test_days_cover_the_range_in_chunks_without_gaps_or_overlap():
    chunks = list(garmin_sync.days(date(2026, 1, 1), date(2026, 3, 1), 27))
    assert chunks[0][0] == date(2026, 1, 1) and chunks[-1][1] == date(2026, 3, 1)
    assert all((last - first).days <= 26 for first, last in chunks)
    assert all(b[0] - a[1] == garmin_sync.timedelta(days=1) for a, b in zip(chunks, chunks[1:]))
    assert list(garmin_sync.days(date(2026, 1, 2), date(2026, 1, 1))) == []


def test_steps_rows():
    rows = garmin_sync.steps_rows([{"calendarDate": "2026-12-20", "totalSteps": 10014, "totalDistance": 8539,
                                    "stepGoal": 10000}, {"totalSteps": 1}])
    assert rows == [{"day": "2026-12-20", "steps": 10014, "distance_m": 8539, "step_goal": 10000}]


def test_sleep_rows_convert_the_milliseconds():
    rows = garmin_sync.sleep_rows([{"calendarDate": "2026-12-20", "sleepTimeSeconds": 32340,
                                    "deepSleepSeconds": 4980, "sleepStartTimestampGMT": 1797715320000,
                                    "sleepEndTimestampGMT": 1797748500000}])
    assert rows[0]["day"] == "2026-12-20" and rows[0]["sleep_s"] == 32340 and rows[0]["deep_s"] == 4980
    assert rows[0]["fell_asleep"] == "2026-12-19T21:22:00+00:00"
    assert rows[0]["rem_s"] is None and rows[0]["woke_up"] == "2026-12-20T06:35:00+00:00"


def test_weight_rows_turn_grams_into_kilograms():
    rows = garmin_sync.weight_rows({"dailyWeightSummaries": [
        {"summaryDate": "2026-12-08", "latestWeight": {"weight": 86400.0, "bmi": 25.1}},
        {"summaryDate": "2026-12-09", "latestWeight": {}}]})
    assert rows == [{"day": "2026-12-08", "weight_kg": 86.4, "bmi": 25.1}]
    assert garmin_sync.weight_rows(None) == []


def test_chunked_fetch_asks_once_per_chunk(monkeypatch):
    monkeypatch.setattr(garmin_sync, "PAUSE", 0)
    asked = []

    def fetch(token, first, last):
        asked.append((first, last))
        return [{"day": first.isoformat()}]

    batches = list(garmin_sync.fetch_days(fetch, 10)("token", date(2026, 1, 1), date(2026, 1, 25)))
    assert len(asked) == 3 and [len(b) for b in batches] == [1, 1, 1]


def test_schema_and_upsert_statements_are_built_from_the_dataset():
    sleep = next(d for d in garmin_sync.DATASETS if d["table"] == "sleep")
    statements = list(garmin_sync.create_statements(sleep))
    assert statements[0] == "CREATE TABLE IF NOT EXISTS sleep (day date PRIMARY KEY)"
    assert "ALTER TABLE sleep ADD COLUMN IF NOT EXISTS deep_s integer" in statements
    upsert = garmin_sync.upsert_statement(sleep)
    assert upsert.startswith("INSERT INTO sleep (day, sleep_s,") and "ON CONFLICT (day) DO UPDATE SET" in upsert
    assert "%(deep_s)s" in upsert and "day = EXCLUDED.day" not in upsert


def test_every_row_function_fills_exactly_the_columns_of_its_table():
    activity = garmin_sync.activity_row({"activityId": 1, "startTimeGMT": "2026-12-01 07:15:03"})
    sample = {"activities": activity,
              "daily_steps": garmin_sync.steps_rows([{"calendarDate": "2026-12-20"}])[0],
              "sleep": garmin_sync.sleep_rows([{"calendarDate": "2026-12-20"}])[0],
              "weight": garmin_sync.weight_rows({"dailyWeightSummaries": [
                  {"summaryDate": "2026-12-20", "latestWeight": {"weight": 1.0}}]})[0]}
    for dataset in garmin_sync.DATASETS:
        expected = {dataset["key"][0]} | {name for name, _ in dataset["columns"]}
        assert set(sample[dataset["table"]]) == expected, dataset["table"]


def test_bearer_token_sends_the_key_as_apikey(monkeypatch):
    sent = {}

    def call(method, path, headers, params=None):
        sent.update(method=method, path=path, auth=headers["Authorization"])
        return " jwt \n"

    monkeypatch.setattr(garmin_sync, "call", call)
    assert garmin_sync.bearer_token("secret") == "jwt"
    assert sent == {"method": "POST", "path": garmin_sync.TOKEN_PATH, "auth": "ApiKey secret"}


def test_api_error_names_the_path_not_the_key():
    assert str(garmin_sync.ApiError(401, "/x")) == "HTTP 401 from /x"


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body.encode()


def too_many(wait):
    headers = {"Retry-After": wait} if wait else {}
    return garmin_sync.urllib.error.HTTPError("https://x/y", 429, "Too Many Requests", headers, None)


def test_call_waits_as_asked_on_429_and_tries_again(monkeypatch):
    answers = [too_many("7"), too_many(""), FakeResponse("ok")]
    waits = []
    monkeypatch.setattr(garmin_sync.time, "sleep", waits.append)

    def urlopen(request, timeout):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(garmin_sync.urllib.request, "urlopen", urlopen)
    assert garmin_sync.call("GET", "/x", {}) == "ok"
    assert waits == [7, garmin_sync.DEFAULT_WAIT]


def test_call_gives_up_after_the_retries(monkeypatch):
    monkeypatch.setattr(garmin_sync.time, "sleep", lambda seconds: None)

    def urlopen(request, timeout):
        raise too_many("1")

    monkeypatch.setattr(garmin_sync.urllib.request, "urlopen", urlopen)
    try:
        garmin_sync.call("GET", "/x", {})
    except garmin_sync.ApiError as error:
        assert error.status == 429
    else:
        raise AssertionError("no ApiError")
