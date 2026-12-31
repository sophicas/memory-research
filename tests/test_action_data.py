import json
import tarfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from scripts import action_data as job


def test_national_audit_and_checkpoint(tmp_path):
    folder = tmp_path / "national/v20261231_120000"
    folder.mkdir(parents=True)
    report = {}
    for rep, source in job.SOURCES.items():
        rows = pa.table(dict(month=["2026-10"] * 2, source_id=[source] * 2,
                             flow=["import", "export"], usd=[0., 5.]))
        for kind in ("panel", "detail"):
            pq.write_table(rows, folder / f"{kind}_{rep}_2026-10.parquet")
        report[rep + "_202610"] = dict(panel=2, detail=2, imports=1)
    (folder / "manifest.json").write_text(json.dumps(report))
    (folder / "panel_comtrade_monthly.parquet").touch()
    job.audit(folder, ["2026-10"])
    target = tmp_path / "candidate.tgz"
    job.archive(tmp_path, folder, target, False)
    with tarfile.open(target) as tar:
        assert len(tar.getnames()) == 5
        assert not any("comtrade" in n or "active" in n for n in tar.getnames())
    pq.write_table(rows, folder / "panel_JP_2026-10.parquet")
    with pytest.raises(ValueError, match="Invalid panel_JP"):
        job.audit(folder, ["2026-10"])


def test_action_is_manual_and_only_uploads_ciphertext():
    workflow = (job.ROOT / ".github/workflows/data.yml").read_text()
    config = yaml.load(workflow, Loader=yaml.BaseLoader)
    assert list(config["on"]) == ["workflow_dispatch"]
    assert set(config["permissions"].values()) == {"read"}
    assert "UN_COMTRADE" not in workflow
    assert config["jobs"]["build"]["steps"][-1]["with"]["path"] == "sealed/*.gpg"
    assert len(job.months("2026-10")) == 58
    with pytest.raises(ValueError):
        job.months("2026-13")


def test_release_only_contains_active_files(tmp_path):
    folder = tmp_path / "national/v20261231_120000"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text("{}")
    (folder.parent / "active.txt").write_text(folder.name)
    (tmp_path / "disclosures").mkdir()
    (tmp_path / "disclosures/active.json").write_text("{}")
    for name, version in [("policy", "p20261231_120000_123456.json"),
                          ("context", "v20261231_120000")]:
        root = tmp_path / name
        root.mkdir()
        (root / "active.txt").write_text(version)
        (root / (version.removesuffix(".json") + ".json")).write_text("{}")
        (root / "private.json").touch()
    target = tmp_path / "ready.tgz"
    job.archive(tmp_path, folder, target, True)
    with tarfile.open(target) as tar:
        assert len(tar.getnames()) == 7
        assert not any("private" in name for name in tar.getnames())


def test_deep_history_windows_and_resume(tmp_path):
    plan = job.windows("2013-01", "2026-10")
    assert len(plan["US"]) == 166 and plan["US"][0] == "2013-01"
    assert len(plan["JP"]) == 118 and plan["JP"][0] == "2017-01"
    assert job.windows("2013-01", "2013-01", True) == {"US": ["2013-01"]}
    assert job.windows("2013-01", "2017-01", True) == {"US": ["2017-01"], "JP": ["2017-01"]}
    (tmp_path / "manifest.json").write_text(json.dumps({"US_201301": {}, "JP_201701": {}}))
    job.validate_resume(tmp_path, plan)
    with pytest.raises(ValueError, match="outside"):
        job.validate_resume(tmp_path, job.windows("2022-01", "2026-10"))


def test_early_japan_requires_label_evidence():
    from memory_intel.orchestration.national import detail_label, memory_label
    args = ("trade_jp_estat", "export", "854232911")
    assert memory_label(*args, "", "2017-01") == "Unspecified ICs"
    assert memory_label(*args, "ダイナミック", "2017-01") == "DRAM"
    assert detail_label(*args, "Unspecified ICs", "2017-01") == "Unspecified ICs"
    assert detail_label(*args, "Unspecified ICs", "2022-01") == "DRAM"


def test_release_inventory_detects_panel_filter_losses(tmp_path):
    plan = {"JP": ["2026-10"]}
    path = tmp_path / "panel_JP_2026-10.parquet"
    row = dict(month="2026-10", reporter="JP", partner="US", revision="HS2022",
               flow="export", hs6="854232", source_id="trade_jp_estat", usd=1.0)
    (tmp_path / "manifest.json").write_text(json.dumps({"JP_202610":{"panel":2}}))
    pq.write_table(pa.Table.from_pylist([row, dict(row, flow="import", usd=0.)]), path)
    assert job.verify_pair_inventory(tmp_path, plan)["reported_zero"] == 1
    pq.write_table(pa.Table.from_pylist([row, dict(row, partner="WW")]), path)
    with pytest.raises(ValueError, match="declarations lost"):
        job.verify_pair_inventory(tmp_path, plan)
    (tmp_path / "panel_JP_2026-09.parquet").touch()
    with pytest.raises(ValueError, match="Unexpected national panel set"):
        job.verify_pair_inventory(tmp_path, plan)
