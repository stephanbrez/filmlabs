# filmlabs

A community resource for finding and comparing film photo labs in a city:
where they are, what they charge, what equipment they use, and how their
prices change over time. **New York City is the first instance**
(`filmlabs.nyc`).

- Data lives in YAML files in this repo; every change arrives as a pull
  request. See [PLAN.md](PLAN.md) for the full plan.
- Code licence: MIT. Data licence (`data/`): CC BY 4.0 — reusers must
  credit the project.

## Development

```sh
uv sync                 # Python tooling (schema, validation, exports)
uv run filmlabs validate
uv run pytest

cd site && npm install  # the site (Astro)
uv run filmlabs export --out site/src/data/site.json  # data -> site JSON
npm run dev
```

The site build reads `site/src/data/site.json` (generated, gitignored);
CI runs the export before `npm run build`.

One-off migration scripts (already run; kept for reference):

```sh
uv run python scripts/migrate_notion.py  # Notion snapshot -> data/labs/*.yaml
uv run python scripts/geocode.py         # fill missing location coordinates
```

## Submissions (Phase 3)

The Tally form ([`/contribute`](https://filmlabsnyc.com/contribute/)) feeds
the `ingest` workflow: each new submission is drafted into a lab-file
change by an AI model, validated and flagged by plain code, and opened as
one pull request per submission. Flagged pull requests get a
`needs-follow-up` label; the submitter's email and files never enter the
repo.

Setup:

1. Create the Tally form (fields per [PLAN.md](PLAN.md) 8.1) and put its
   id in `city.yaml` (`form: {tally_id: ...}`).
2. Repository secrets: `TALLY_API_KEY`, and for the drafting model
   `FILMLABS_LLM_BASE_URL`, `FILMLABS_LLM_MODEL`, `FILMLABS_LLM_API_KEY`
   (any OpenAI-compatible chat endpoint).
3. The workflow runs hourly; `uv run filmlabs ingest --dry-run` tests the
   pipeline locally (writes nothing).

The form's lab picker is a static dropdown — refresh it when a lab is
added by pasting the output of:

```sh
grep -h '^name:' data/labs/*.yaml | sed 's/^name: *//' | sort
```

## Start your own city

Fork this repo, replace `city.yaml` and `data/` (start from
`examples/example-city/`), set up your contribution form and hosting, and
deploy. Details in [PLAN.md](PLAN.md) section 6.0.
