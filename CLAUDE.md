# Humans metrics

## Backfills

When asked to “backfill with N workers”, read [Monthly backfill in Claude Cloud](BACKFILL.md#monthly-backfill-in-claude-cloud) and carry it out from setup through the pull request. Keep up to N workers busy until every available month is complete. For N Claude agents, give each agent one unique `--month` at a time. Otherwise run the helper once with `--workers N`.

By default, rebuild changed-line coverage, code survival and hidden coupling from cached snapshots and Git. Only run a Reforge rescore, retest or live API collection if explicitly requested. One coordinator verifies the combined results, builds the site once and opens a single PR against `main`. Return the PR link, validation results and any gaps.

For other changes, follow the pull request rules in [AGENTS.md](AGENTS.md).
