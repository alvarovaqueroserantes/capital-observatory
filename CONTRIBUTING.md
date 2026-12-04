# Contributing

Thanks for your interest. This project is an **evidence-first** observatory; the
guiding rule is that a claim must be traceable to a source document.

## Ground rules

- Keep every claim **source-linked**: preserve original URLs, identifiers,
  document hashes, amendments and the distinct economic / filing / publication /
  observation / ingestion times.
- **Never** convert a holding snapshot into a transaction, a range into an exact
  amount, a provider attribution into a verified owner, or a community claim into
  a filing fact.
- Count one economic event once while retaining every filing, row, correction and
  parser version that supports it.
- Do not paste credentials, personal data, account exports or private messages
  into the repository.
- A source is *covered* only after the gates in `docs/roadmap.md` pass (access and
  rights, field quality, temporal replay, identity, output, cost).
- Write repository content in **English**.

## Development

```bash
git clone 
cd capital-observatory
pip install -e ".[test]"
pytest -q
```

Run the stack with `make init` (Docker/Podman + Compose v2) — see the README.

## Pull requests

- One focused change per pull request; add or update tests.
- Run `pytest -q` before pushing.
- Do not add a source, schedule or claim without the corresponding gate evidence.
- Never commit secrets; `.env` is git-ignored on purpose.
