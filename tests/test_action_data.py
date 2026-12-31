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
