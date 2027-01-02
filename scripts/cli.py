"""Manual CLI for backups, restore, snapshots, demo snapshot builds, and refresh."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from memory_intel.audit import AuditLog, DeletionLog  # noqa: E402
from memory_intel.backups import BackupManager  # noqa: E402
from memory_intel.orchestration import (  # noqa: E402
    RefreshOrchestrator,
    build_demo_snapshot,
    build_wave1_snapshot,
)
from memory_intel.snapshots import SnapshotBuilder  # noqa: E402


def _cmd_backup(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    backups_dir = Path(args.backups_dir)
    audit_log = AuditLog(data_dir / "audit" / "audit_log.jsonl")
    deletion_log = DeletionLog(data_dir / "audit" / "deletions.jsonl", audit_log=audit_log)
    mgr = BackupManager(
        data_dir,
        backups_dir,
        keep=args.keep,
        audit_log=audit_log,
        deletion_log=deletion_log,
    )
    archive = mgr.create_backup(label=args.label, actor="cli")
    print(json.dumps({"status": "ok", "archive": str(archive)}, indent=2))
    return 0


def _cmd_restore(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    backups_dir = Path(args.backups_dir)
    mgr = BackupManager(data_dir, backups_dir)
    result = mgr.restore_backup(
        args.archive,
        args.target_dir,
        verify_manifests=not args.no_verify,
        actor="cli",
    )
    print(json.dumps(result, indent=2))
    return 0


def _cmd_snapshots(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    builder = SnapshotBuilder(data_dir / "snapshots")
    manifests = builder.list_snapshots()
    last_good = builder.get_last_good_id()
    print(json.dumps({"last_good": last_good, "snapshots": manifests}, indent=2))
    return 0


def _cmd_build_demo_snapshot(args: argparse.Namespace) -> int:
    job = build_demo_snapshot(
        data_dir=args.data_dir,
        backups_dir=args.backups_dir,
        fixtures_dir=args.fixtures_dir,
    )
    print(json.dumps(job.to_dict(), indent=2))
    return 0 if job.status == "succeeded" else 1


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def _cmd_build_wave1_snapshot(args: argparse.Namespace) -> int:
    from memory_intel.ingestion.errors import GateNotApprovedError

    try:
        result = build_wave1_snapshot(
            allow_wave1_keyless=bool(args.allow_wave1_keyless),
            data_dir=args.data_dir,
            backups_dir=args.backups_dir,
            periods=_split_csv(args.periods),
            products=_split_csv(args.products) or ("854232", "852351"),
            eurostat_reporters=_split_csv(args.eurostat_reporters) or ("EU27_2020",),
            singstat_time_filter=args.singstat_time_filter,
            singstat_max_pages=args.singstat_max_pages,
            promote=bool(args.promote),
            actor="cli",
        )
    except (GateNotApprovedError, ValueError) as exc:
        print(json.dumps({"status": "refused", "error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    print(json.dumps(result.to_dict(), indent=2))
    return 0 if result.status in {"succeeded", "partial"} else 1


def _cmd_check_candidates(args: argparse.Namespace) -> int:
    from memory_intel.ingestion.preflight import check_candidates

    try:
        report = check_candidates(args.month, args.hs6, args.japan_table)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


def _cmd_refresh(args: argparse.Namespace) -> int:
    orchestrator = RefreshOrchestrator(
        data_dir=args.data_dir,
        backups_dir=args.backups_dir,
    )
    fetcher = None
    if not args.synthetic_fixtures:
        from memory_intel.ingestion.fetcher_service import build_source_fetcher

        fetcher = build_source_fetcher(
            config_path=REPO_ROOT / "config" / "app.yaml",
            sources_dir=REPO_ROOT / "config" / "sources",
            raw_dir=Path(args.data_dir) / "raw",
            vintage_id=args.vintage_id,
        )
    job = orchestrator.run_refresh(
        synthetic_fixtures=bool(args.synthetic_fixtures),
        sources=args.source or None,
        source_fetcher=fetcher,
        actor="cli",
    )
    print(json.dumps(job.to_dict(), indent=2))
    return 0 if job.status == "succeeded" else 1


def _add_export_filter_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--date-from", default=None)
    parser.add_argument("--date-to", default=None)
    parser.add_argument("--reporter", default=None)
    parser.add_argument("--partner", default=None)
    parser.add_argument("--flow", default=None)
    parser.add_argument("--hs-code", default=None)
    parser.add_argument("--product-group", default=None)
    parser.add_argument("--source-id", default=None)
    parser.add_argument("--valuation-basis", default=None)
    parser.add_argument("--status", default=None)
    parser.add_argument("--search", default=None)
    parser.add_argument("--include-reexports", action="store_true")


def _collect_export_filters(args: argparse.Namespace) -> dict[str, object]:
    return {
        "date_from": args.date_from,
        "date_to": args.date_to,
        "reporter": args.reporter,
        "partner": args.partner,
        "flow": args.flow,
        "hs_code": args.hs_code,
        "product_group": args.product_group,
        "source_id": args.source_id,
        "valuation_basis": args.valuation_basis,
        "status": args.status,
        "search": args.search,
        "include_reexports": bool(args.include_reexports),
    }


def _cmd_export_briefing(args: argparse.Namespace) -> int:
    import hashlib

    from memory_intel.api.catalog_reader import CatalogReader
    from memory_intel.api.snapshot_reader import SnapshotReader
    from memory_intel.reporting.html_briefing import render_html_briefing

    reader = SnapshotReader(Path(args.data_dir))
    bundle = reader.load_snapshot(args.snapshot_id)
    rows = reader.merged_observations(bundle)
    catalog = CatalogReader(REPO_ROOT)
    html = render_html_briefing(bundle, catalog=catalog, rows=rows, generated_ts=args.generated_ts)
    data = html.encode("utf-8")
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    print(
        json.dumps(
            {
                "status": "ok",
                "output": str(out_path),
                "snapshot_id": bundle.snapshot_id,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            },
            indent=2,
        )
    )
    return 0


def _cmd_export_csv(args: argparse.Namespace) -> int:
    import hashlib

    from memory_intel.api.snapshot_reader import SnapshotReader
    from memory_intel.reporting.exporters import export_csv

    reader = SnapshotReader(Path(args.data_dir))
    bundle = reader.load_snapshot(args.snapshot_id)
    rows = reader.merged_observations(bundle)
    data, meta = export_csv(
        bundle,
        rows,
        bom=bool(args.bom),
        include_caveats_header=bool(args.include_caveats_header),
        filters=_collect_export_filters(args),
        generated_ts=args.generated_ts,
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    print(
        json.dumps(
            {
                "status": "ok",
                "output": str(out_path),
                "snapshot_id": bundle.snapshot_id,
                "row_count": meta["row_count"],
                "bom": meta["bom"],
                "include_caveats_header": meta["include_caveats_header"],
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            },
            indent=2,
        )
    )
    return 0


def _cmd_export_json(args: argparse.Namespace) -> int:
    import hashlib

    from memory_intel.api.snapshot_reader import SnapshotReader
    from memory_intel.reporting.exporters import export_json_bytes

    reader = SnapshotReader(Path(args.data_dir))
    bundle = reader.load_snapshot(args.snapshot_id)
    rows = reader.merged_observations(bundle)
    data = export_json_bytes(
        bundle,
        rows,
        filters=_collect_export_filters(args),
        generated_ts=args.generated_ts,
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    print(
        json.dumps(
            {
                "status": "ok",
                "output": str(out_path),
                "snapshot_id": bundle.snapshot_id,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            },
            indent=2,
        )
    )
    return 0


def _cmd_mirror_audit(args: argparse.Namespace) -> int:
    from memory_intel.api.snapshot_reader import SnapshotReader
    from memory_intel.reporting.mirror_audit import (
        build_mirror_audit_report,
        render_mirror_audit_markdown,
    )

    reader = SnapshotReader(Path(args.data_dir))
    bundle = reader.load_snapshot(args.snapshot_id)
    report = build_mirror_audit_report(
        bundle.mirror_comparisons,
        snapshot_id=bundle.snapshot_id,
        discrepancy_threshold_pct=float(args.threshold_pct),
        top_n=int(args.top_n),
    )
    rendered = (
        render_mirror_audit_markdown(report)
        if args.format == "markdown"
        else json.dumps(report, indent=2)
    )
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    "status": "ok",
                    "output": str(out_path),
                    "format": args.format,
                    "snapshot_id": bundle.snapshot_id,
                    "discrepancy_count": report["summary"]["discrepancy_count"],
                },
                indent=2,
            )
        )
    else:
        print(rendered)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="memory-intel",
        description="Global Memory Industry Intelligence operational CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_backup = sub.add_parser("backup", help="Create a local zip backup outside data/")
    p_backup.add_argument("--label", default="manual")
    p_backup.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_backup.add_argument("--backups-dir", default=str(REPO_ROOT / "backups"))
    p_backup.add_argument("--keep", type=int, default=5)
    p_backup.set_defaults(func=_cmd_backup)

    p_restore = sub.add_parser("restore", help="Restore a zip backup safely and verify hashes")
    p_restore.add_argument("--archive", required=True)
    p_restore.add_argument("--target-dir", required=True)
    p_restore.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_restore.add_argument("--backups-dir", default=str(REPO_ROOT / "backups"))
    p_restore.add_argument("--no-verify", action="store_true")
    p_restore.set_defaults(func=_cmd_restore)

    p_snaps = sub.add_parser("snapshots", help="List retained snapshots and last_good pointer")
    p_snaps.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_snaps.set_defaults(func=_cmd_snapshots)

    p_demo = sub.add_parser(
        "build-demo-snapshot",
        help="Build and promote an explicitly labelled SYNTHETIC demo snapshot offline",
    )
    p_demo.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_demo.add_argument("--backups-dir", default=str(REPO_ROOT / "backups"))
    p_demo.add_argument("--fixtures-dir", default=str(REPO_ROOT / "tests" / "fixtures"))
    p_demo.set_defaults(func=_cmd_build_demo_snapshot)

    p_w1 = sub.add_parser(
        "build-wave1-snapshot",
        help="Ingest bounded keyless Wave 1 sources (ECB non-TWD, Eurostat, SingStat) into a REAL_PARTIAL snapshot",
    )
    p_w1.add_argument(
        "--allow-wave1-keyless",
        action="store_true",
        help="Explicit opt-in for the 3 verified keyless Wave 1 sources (keeps config/app.yaml Gate 1 closed)",
    )
    p_w1.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_w1.add_argument("--backups-dir", default=str(REPO_ROOT / "backups"))
    p_w1.add_argument("--periods", default="2025-11", help="YYYY-MM list or inclusive range e.g. 2024-01:2025-12 (max 24 months)")
    p_w1.add_argument("--products", default="854232,852351", help="Comma-separated HS6 product codes")
    p_w1.add_argument(
        "--eurostat-reporters",
        default="EU27_2020",
        help="EU27_2020 alone or member list e.g. DE,NL,IE,FR,IT,AT",
    )
    p_w1.add_argument(
        "--singstat-time-filter",
        default=None,
        help="Optional explicit SingStat timeFilter (e.g., '2025 Nov'); defaults to converted --periods",
    )
    p_w1.add_argument("--singstat-max-pages", type=int, default=12)
    p_w1.add_argument(
        "--promote",
        action="store_true",
        help="Promote the resulting REAL_PARTIAL snapshot as last_good (with pre-promote zip backup)",
    )
    p_w1.set_defaults(func=_cmd_build_wave1_snapshot)

    check = sub.add_parser("check-candidates", help="Offline Wave 2 and Hong Kong request checks")
    check.add_argument("--month", required=True)
    check.add_argument("--hs6", default="854232")
    check.add_argument("--japan-table", help="Optional e-Stat table ID for request validation only")
    check.set_defaults(func=_cmd_check_candidates)

    p_ref = sub.add_parser("refresh", help="Run the 13-step refresh orchestrator")
    p_ref.add_argument(
        "--synthetic-fixtures",
        action="store_true",
        help="Use offline SYNTHETIC test fixtures instead of live sources (required while Gate 1 closed)",
    )
    p_ref.add_argument("--vintage-id", help="Explicit source vintage for non-synthetic refresh")
    p_ref.add_argument("--source", action="append", help="Specific source_id (repeatable)")
    p_ref.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_ref.add_argument("--backups-dir", default=str(REPO_ROOT / "backups"))
    p_ref.set_defaults(func=_cmd_refresh)

    p_brief = sub.add_parser(
        "export-briefing",
        help="Export self-contained 14-section Executive HTML Briefing (inline ECharts, zero CDN)",
    )
    p_brief.add_argument("--output", default=str(REPO_ROOT / "data" / "exports" / "executive_briefing.html"))
    p_brief.add_argument("--snapshot-id", default=None)
    p_brief.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_brief.add_argument("--generated-ts", default=None)
    p_brief.set_defaults(func=_cmd_export_briefing)

    p_csv = sub.add_parser("export-csv", help="Export filtered trade observations as CSV")
    p_csv.add_argument("--output", default=str(REPO_ROOT / "data" / "exports" / "trade_export.csv"))
    p_csv.add_argument("--snapshot-id", default=None)
    p_csv.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_csv.add_argument("--bom", action="store_true", help="Prepend UTF-8-BOM for Excel on Windows")
    p_csv.add_argument(
        "--include-caveats-header",
        action="store_true",
        help="Prepend #-prefixed metadata & caveats header lines",
    )
    p_csv.add_argument("--generated-ts", default=None)
    _add_export_filter_args(p_csv)
    p_csv.set_defaults(func=_cmd_export_csv)

    p_json = sub.add_parser("export-json", help="Export filtered trade observations as JSON envelope")
    p_json.add_argument("--output", default=str(REPO_ROOT / "data" / "exports" / "trade_export.json"))
    p_json.add_argument("--snapshot-id", default=None)
    p_json.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_json.add_argument("--generated-ts", default=None)
    _add_export_filter_args(p_json)
    p_json.set_defaults(func=_cmd_export_json)

    rich = sub.add_parser("refresh-eu", help="Build a candidate from active SG/FX plus paired Comext data")
    rich.add_argument("--data-dir", type=Path, default=REPO_ROOT / "data")
    rich.add_argument("--products", default="854232,852351,847330")
    rich.add_argument("--allow-wave1-keyless", action="store_true")

    def run_rich(args):
        from memory_intel.orchestration.rich import refresh_eu
        result = refresh_eu(args.data_dir, allow_wave1_keyless=args.allow_wave1_keyless,
                            products=args.products.split(","))
        print(result["snapshot_id"])
        return 0

    rich.set_defaults(func=run_rich)
    context = sub.add_parser("refresh-context")
    context.add_argument("--start-year", type=int)
    context.add_argument("--allow-live", action="store_true")
    context.add_argument("--data-dir", type=Path, default=REPO_ROOT / "data")

    def run_context(args):
        from dotenv import load_dotenv

        from memory_intel.orchestration.context import refresh_context
        load_dotenv(REPO_ROOT / ".env", interpolate=False)
        refresh_context(args.data_dir, allow_live=args.allow_live, start_year=args.start_year)
        return 0

    context.set_defaults(func=run_context)
    wave2 = sub.add_parser("pull-wave2")
    wave2.add_argument("--month", required=True)
    wave2.add_argument("--product", default="854232")
    wave2.add_argument("--japan-table")

    def run_wave2(args):
        from memory_intel.orchestration.keyed import pull_trade
        print(json.dumps(pull_trade(args.month, args.product, REPO_ROOT / ".env",
                                    REPO_ROOT / "data", args.japan_table)))
        return 0

    wave2.set_defaults(func=run_wave2)
    keyed_range = sub.add_parser("pull-wave2-range", help="Pull a bounded keyed trade candidate panel without promotion")
    keyed_range.add_argument("--start", required=True)
    keyed_range.add_argument("--end", required=True)
    keyed_range.add_argument("--product", default="854232")
    keyed_range.add_argument("--japan-table")

    def run_keyed_range(args):
        from memory_intel.orchestration.keyed import pull_trade_range
        from dotenv import load_dotenv
        load_dotenv(REPO_ROOT / ".env", interpolate=False)
        print(json.dumps(pull_trade_range(args.start, args.end, args.product, REPO_ROOT / ".env", REPO_ROOT / "data", args.japan_table)))
        return 0

    keyed_range.set_defaults(func=run_keyed_range)
    history = sub.add_parser("refresh-history")
    history.add_argument("--allow-live", action="store_true")

    history.add_argument("--start-year", type=int)
    history.add_argument(
        "--end",
        default=None,
        help="Optional final month (YYYY-MM); defaults using Eurostat expected lag",
    )
    mode = history.add_mutually_exclusive_group()
    mode.add_argument("--cn8", action="store_true")
    mode.add_argument("--include-proxies", action="store_true",
                      help="Also collect four separate equipment and computing series")
    history.add_argument("--resume", help="Continue an interrupted, verified vintage")

    def run_history(args):
        from memory_intel.orchestration.history import build_history
        end = args.end.strip() if isinstance(args.end, str) else None
        print(build_history(REPO_ROOT / "data", allow_live=args.allow_live, end=end or None,
                            detail=args.cn8, resume=args.resume, start_year=args.start_year,
                            include_proxies=args.include_proxies))
        return 0

    history.set_defaults(func=run_history)

    p_mirror = sub.add_parser(
        "mirror-audit",
        help="Generate exporter-FOB vs importer-CIF mirror-gap reconciliation report (JSON or Markdown)",
    )
    p_mirror.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_mirror.add_argument("--snapshot-id", default=None)
    p_mirror.add_argument("--threshold-pct", type=float, default=10.0)
    p_mirror.add_argument("--top-n", type=int, default=20)
    p_mirror.add_argument("--format", choices=("json", "markdown"), default="json")
    p_mirror.add_argument("--output", default=None, help="Optional output file path (prints to stdout if omitted)")
    p_mirror.set_defaults(func=_cmd_mirror_audit)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
