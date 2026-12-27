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
from memory_intel.orchestration import RefreshOrchestrator, build_demo_snapshot  # noqa: E402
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


def _cmd_refresh(args: argparse.Namespace) -> int:
    orchestrator = RefreshOrchestrator(
        data_dir=args.data_dir,
        backups_dir=args.backups_dir,
    )
    job = orchestrator.run_refresh(
        synthetic_fixtures=bool(args.synthetic_fixtures),
        sources=args.source or None,
        actor="cli",
    )
    print(json.dumps(job.to_dict(), indent=2))
    return 0 if job.status == "succeeded" else 1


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

    p_ref = sub.add_parser("refresh", help="Run the 13-step refresh orchestrator")
    p_ref.add_argument(
        "--synthetic-fixtures",
        action="store_true",
        help="Use offline SYNTHETIC test fixtures instead of live sources (required while Gate 1 closed)",
    )
    p_ref.add_argument("--source", action="append", help="Specific source_id (repeatable)")
    p_ref.add_argument("--data-dir", default=str(REPO_ROOT / "data"))
    p_ref.add_argument("--backups-dir", default=str(REPO_ROOT / "backups"))
    p_ref.set_defaults(func=_cmd_refresh)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
