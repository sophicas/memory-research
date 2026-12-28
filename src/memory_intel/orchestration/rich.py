"""Bounded multi-reporter Wave 1 refresh with retained SG and FX vintages."""
from pathlib import Path

import pyarrow.parquet as pq

from . import wave1 as w


def refresh_eu(data_dir: Path, *, allow_wave1_keyless: bool, products: list[str]):
    if not allow_wave1_keyless:
        raise ValueError("Explicit --allow-wave1-keyless required")
    audit = w.AuditLog(data_dir / "audit/audit_log.jsonl")
    builder = w.SnapshotBuilder(data_dir / "snapshots", audit_log=audit,
        deletion_log=w.DeletionLog(data_dir / "audit/deletions.jsonl", audit_log=audit))
    root = data_dir / "snapshots" / str(builder.get_last_good_id())
    manifest = builder.load_manifest()
    if manifest["is_synthetic"] or manifest["data_label"] != "REAL_PARTIAL":
        raise ValueError("A real partial source snapshot is required")
    old = pq.read_table(root / "observations_normalized.parquet").to_pylist()
    rates = pq.read_table(root / "fx_rates.parquet").to_pylist()
    rows = [r for r in old if r["source_id"] == "trade_sg_singstat"]
    periods = sorted({r["period_key"] for r in old})
    reporters = ["DE", "NL", "IE", "FR", "IT", "AT"]
    if len(periods) > 24 or not products or not set(products) <= {"854232", "852351", "847330"}:
        raise ValueError("Outside bounded refresh scope")
    sid = "trade_eurostat_comext"
    adapter = w.EurostatComextAdapter(w._load_source_config(sid, allow_wave1_keyless=True),
        app_config={"gate_status": {"gate_1_approved": True, "live_ingestion_enabled": True}})
    writer = w.RawArtifactWriter(data_dir / "raw")
    vintage = w._utc_vintage()
    fresh = []
    for period in periods:
        for product in dict.fromkeys(products):
            url = adapter.base_url
            params = dict(product=product, reporter=reporters, time=period, lang="en",
                          indicators=["VALUE_IN_EUROS", "QUANTITY_IN_100KG"])
            response = adapter._http_get(url, params=params)
            if response.status_code != 200 or adapter.is_mocked_or_synthetic:
                raise ValueError("Expected an official HTTP 200 response")
            stamp = w._utc_iso()
            ref = writer.write(source_id=sid, vintage=vintage, artifact_id=f"comext_{product}_{period}",
                               ext="json", payload=response.content, url=url, params=params, http_status=200,
                               retrieved_at=stamp, content_type=response.headers.get("content-type"))
            cells = adapter.parse(response.content)
            batch = w.normalize_eurostat_records(
                [r for r in cells if r["indicators"] == "VALUE_IN_EUROS"],
                [r for r in cells if r["indicators"] == "QUANTITY_IN_100KG"],
                vintage_id=vintage, raw_artifact_id=ref.metadata.artifact_id,
                source_url=url, retrieval_ts_utc=stamp)
            if {(r["period_key"], r["product_code_native"], r["reporter_code_native"]) for r in batch} != {
                    (period, product, reporter) for reporter in reporters}:
                raise ValueError(f"Incomplete scope {period} {product}")
            fresh.extend(batch)
    norm = w.ObservationNormalizer().normalize_and_validate(fresh, is_synthetic=False, data_label="REAL_PARTIAL")
    if norm.invalid_records:
        raise ValueError("Invalid normalization")
    rows.extend(norm.observations)
    return save(builder, rows, rates, {**manifest["source_vintages"], sid: vintage}, periods, reporters)


def save(builder, rows, rates, vintages, periods, reporters):
    derived = w.DerivedIndicatorBuilder().build_derived_rows(rows, rates)
    index = {r["observation_id"]: r for r in derived}
    validation = w.ValidationEngine().validate_batch(rows, derived_by_obs_id=index)
    queue = w.QuarantineQueue()
    for issue in validation.issues:
        if issue.severity in {"error", "quarantine"}:
            queue.enqueue(issue)
    pairs = w.MirrorComparisonEngine().compare(rows, derived_by_obs_id=index)
    backend = w.DuckDBStorageBackend(":memory:")
    for table, records in {
        "observations_normalized": rows, "trade_observations_derived": derived, "fx_rates": rates,
        "validation_issues": [i.to_dict() for i in validation.issues],
        "quarantine_queue": queue.to_records(), "mirror_comparisons": pairs,
    }.items():
        backend.write_table(table, records)
    return builder.build_snapshot(backend=backend, source_vintages=vintages,
        coverage_summary=dict(periods=periods, latest_period=periods[-1], observation_count=len(rows),
                              requested_eurostat_reporters=reporters, sources_succeeded=sorted(vintages)),
        stale_sources=[], warnings=["Retained SingStat and FX vintages. HS 847330 includes non-memory parts."],
        data_label="REAL_PARTIAL", is_synthetic=False,
        validation_summary=dict(total_issues=len(validation.issues), quarantined_count=len(queue.list_entries())))
