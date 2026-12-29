# garmin-personal-api-sync

Copies your own Garmin Connect data into your own PostgreSQL, with Garmin's official **Personal API**. There
is no login, no password and no MFA on the server: just an API key that you make yourself and that is
read-only. The data is plain SQL tables, so you can use it with anything: `psql`, a notebook, Metabase,
Superset. A ready-made **Grafana dashboard** is included, and it is optional.

It fetches four datasets:

| Table | What | One row per |
|---|---|---|
| `activities` | type, distance, duration, heart rate, speed, ascent, calories, cadence, VO2max and more (the whole activity is also kept as JSON in `raw`) | activity |
| `daily_steps` | steps, distance, step goal | day |
| `sleep` | total, deep, light, REM and awake time, fell asleep, woke up, breathing | night |
| `weight` | weight in kg | measurement |

The optional Grafana dashboard shows distance, time and ascent per month, kilometres per month per year, pace, heart
rate, VO2max, pace against heart rate, the fastest and longest activities, sleep, steps and weight.

![Overview of all activities](docs/screenshots/overview.png)
![Running](docs/screenshots/running.png)
![Sleep, steps and weight](docs/screenshots/health.png)

The screenshots show made-up data (`docs/demo-data.sql`), not a real account.

> Not affiliated with or endorsed by Garmin. This uses the public Personal API for your own data, for
> personal, non-commercial use, under Garmin's terms.

## Quick start

You need Docker with the Compose plugin.

1. Make an API key: on connect.garmin.com open Settings, then Personal API Key, and choose how long it
   lasts (at most a year). If you want multi-factor authentication on your Garmin account, turn it on
   there; it does not affect this key.
2. Configure and start:

   ```bash
   cp .env.example .env
   # edit .env: the API key, a database password, and a Grafana password if you want Grafana
   docker compose --profile grafana up -d --build
   ```

   Leave out `--profile grafana` if you already have a Grafana (see below).
3. The first sync fetches the history (`GARMIN_HISTORY_DAYS`, five years by default) and takes a few
   minutes. Follow it with `docker compose logs -f sync`.
4. Open http://localhost:3000 (`GRAFANA_PORT`; only reachable from the same machine), log in as `admin`
   with `GRAFANA_ADMIN_PASSWORD`, and open the dashboard "Garmin".

## Try it without a Garmin account

Start the stack with any key (the sync then logs that the key is rejected), load the made-up data and
look around:

```bash
docker compose --profile grafana up -d --build
docker compose exec -T db psql -U garmin -d garmin < docs/demo-data.sql
```

Real data replaces it: the sync overwrites rows with the same id and day, but leaves the rest, so
start from an empty database (`docker compose down -v`) when you switch to your key.

## Using your own Grafana

Add a PostgreSQL datasource with the uid `garmin-pg`, host `db:5432` (or wherever the database is
reachable from your Grafana), database `garmin`, user `grafana_ro` and your `POSTGRES_PASSWORD`; the
sync creates that read-only login. `grafana/provisioning/datasources/garmin.yml` is the same thing as
a provisioning file. Then import `grafana/dashboards/garmin.json`. The database is not published on a
port; put the containers on a shared Docker network or publish the port yourself.

## Settings (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `GARMIN_PERSONAL_API_KEY` | | The key from step 1. |
| `POSTGRES_PASSWORD` | | Database password, also used for the read-only login. |
| `GARMIN_SYNC_INTERVAL` | `3600` | Seconds between syncs. |
| `GARMIN_HISTORY_DAYS` | `1825` | How far back the very first sync goes. |
| `GRAFANA_PORT` | `3000` | Host port of the optional Grafana (bound to 127.0.0.1). |
| `GARMIN_DB_HOST`, `GARMIN_DB_NAME`, `GARMIN_DB_USER` | `db`, `garmin`, `garmin` | Where the database is, if you do not use the compose file as it is. |

## How it works

Every interval the script trades the API key for a bearer token (valid for 24 hours) and, per dataset,
asks for what is new since the newest row it has, minus a week so late edits are picked up. Rows are
upserted, so running it again never duplicates anything. Each batch is saved as it arrives, and new
columns are added to existing tables when a later version needs them.

- **Too many requests:** Garmin answers 429 now and then, mostly during the first sync. The script
  waits as long as Garmin asks, tries again a few times and otherwise continues in the next round
  from where it stopped.
- **Key expired:** after at most a year the key stops working. The sync logs `key expired or rejected`
  and tries again every interval; make a new key, put it in `.env` and run `docker compose up -d`.
- **Privacy:** `raw` holds the complete activity as Garmin returns it, including your name, profile
  picture links and the start and end coordinates. The database is only on the compose network; keep
  it that way and leave it out of shared backups if that matters to you.

## Layout

```
garmin_sync.py            the sync (standard library plus psycopg)
tests/                    unit tests
Dockerfile, docker-compose.yml, .env.example
grafana/                  the dashboard and the provisioning files
docs/                     screenshots and demo-data.sql (made-up data)
.github/workflows/        CI, the release and the image build
renovate.json             weekly dependency updates
CONTRIBUTING.md           how to contribute and how a release is made
pyproject.toml            ruff and pytest settings
```

## Development

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff check . && .venv/bin/python -m pytest -q
```

The tests cover the pure parts (mapping Garmin's fields to columns, paging, date chunking, where to
start, the token request and the retry on 429). The field names come from Garmin's Personal API
responses; if a column stays empty for you, look in `raw` for the name Garmin used and open an issue.

Releases and the image: see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT, see `LICENSE`.
