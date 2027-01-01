# Command-line tools

[Documentation](../docs/README.md) · [Workflows](../.github/workflows/) · [Windows launchers](windows/)

Run commands from the repository root. Start with `python scripts/cli.py --help`. Some scripts are imported by tests and workflows as Python modules. Their filenames are part of that interface.

| Task | Entry points |
| --- | --- |
| Test selected changes | `python scripts/verify_changes.py --tests tests/test_api.py` runs pytest only. |
| Verify before pushing | `python scripts/verify_changes.py` runs pytest, TypeScript, the frontend build and Git whitespace checks. Use `--verbose` locally for diagnostics. Review changed files and stage the rebuilt distribution separately. |
| Collect national or restricted research data | [National refresh](refresh_national.py), [Comtrade refresh](refresh_asia.py), [local preview](serve_local_preview.py) |
| Check coverage | [Ingest checks](audit_ingest.py), [country pairs](audit_pairs.py), [Taiwan reference files](audit_taiwan.py), [World totals](review_world.py) |
| Investigate regional issues | [EU](review_eu_memory.py), [US](review_us_memory.py), [Japan](review_japan.py), [Hong Kong](review_hk.py), [Singapore](reconcile_sg.py) |
| Review new releases | [Publication changes](watch_publications.py), [weekly reconciliation](weekly_reconciliation.py), [modern CN8](weekly_cn8.py), [release comparison](compare_releases.py) |
| Check financial evidence | [Disclosures](refresh_disclosures.py), [currency translation](financial_fx.py), [issuer monitoring](watch_financials.py), [reconciliation](reconcile_financials.py) |
| Prepare a release | [National verification](verify_national_release.py), [staging](stage_release.sh), [bundle builder](prepare_cloud_run_bundle.py) |

For source permissions and the difference between a research candidate and an accepted release, see the [licensing log](../docs/sources/licensing.md) and [deployment guide](../docs/guides/deployment.md).
