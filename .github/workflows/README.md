# workflows

What runs on GitHub. None of it is needed to use the dashboard.

| Workflow | When | Does |
|---|---|---|
| [`ci.yml`](ci.yml) | Every PR and push to `main` | ruff and the unit tests, a check that the compose file is valid and that the dashboard is valid JSON. The job `test` is the check `main` requires |
| [`release.yml`](release.yml) | By hand: Actions → Release | Tags `main` with the next version (from the PR titles: `feat:`, `fix:`, `feat!:`), writes the release notes and builds the image |
| [`image.yml`](image.yml) | Called by `release.yml`, or by hand: Actions → Image | Builds `ghcr.io/roffaboy/garmin-personal-api-dashboard` for a release tag and pushes `<version>`, `<major>.<minor>` and `latest` |

Renovate ([`renovate.json`](../../renovate.json)) opens a PR every week with new versions of the base
image, the Python packages, the compose images and the actions; patch updates merge by themselves once
the checks pass.
