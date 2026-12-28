# Contributing

Issues and pull requests are welcome, especially a column that stays empty for you (the field names
come from Garmin's Personal API responses; say which one in `raw` holds the value) or a panel that
shows the wrong thing.

## Before you open a pull request

```sh
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff check . && .venv/bin/python -m pytest -q
```

The dashboard is `grafana/dashboards/garmin.json`; keep it valid JSON. A change to the sync needs a
test in `tests/`. The screenshots in the README use made-up data (`docs/demo-data.sql`), so a
dashboard change that moves a panel is a reason to redo them.

## Pull requests, versions and releases

PR titles follow [Conventional Commits](https://www.conventionalcommits.org) (`feat:`, `fix:`,
`chore:`) and are squash-merged, since the version and the release notes come from them.

To release, open **Actions, Release, Run workflow** on GitHub. It tags `main` with the next version
(`feat:` raises the minor, `feat!:` the major, anything else the patch; or pick one yourself), writes
the notes from the merged PRs and publishes the image to
`ghcr.io/roffaboy/garmin-personal-api-dashboard` with the tags `<version>`, `<major>.<minor>` and `latest`.

[Renovate](renovate.json) opens a PR every week with new versions of the base image, the Python
packages, the compose images and the GitHub actions; patch updates merge by themselves once the checks
pass. A new Postgres major is left alone, because it cannot read the old data directory.
