# Testing

[Documentation](../docs/README.md) · [Browser tests](../frontend/e2e/) · [CI workflow](../.github/workflows/ci.yml)

Run `python -m pytest -q` from the repository root. The suite uses local fixtures and temporary files. A comparison with the active snapshot can be skipped when that snapshot is absent.

| Area | Focused tests |
| --- | --- |
| Configuration, schemas and bilingual terminology | [Configuration](test_configs.py), [schemas](test_schemas.py), [methodology API](test_api.py) |
| Source parsing and normalization | [Adapters](test_adapters.py), [normalization](test_normalization.py), [fixtures](fixtures/) |
| Customs and coverage | [Backfills](test_backfill.py), [Japan](test_jp_world.py), [Taiwan](test_taiwan_reference.py), [weekly checks](test_weekly_reconciliation.py) |
| Exports and packaging | [Reproducibility](test_exports_repro.py), [Cloud Run bundle](test_cloud_run_bundle.py) |

Run `npx tsc --noEmit` and `npm run build` in `frontend/`. Browser tests expect a synthetic snapshot. Follow the CI workflow in an isolated checkout to avoid replacing a working data selection.
