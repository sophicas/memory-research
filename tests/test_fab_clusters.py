"""Validate config/supply_chain/fab_clusters.yaml structure, coordinates, and company linkage."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
FAB_CLUSTERS_PATH = REPO_ROOT / "config" / "supply_chain" / "fab_clusters.yaml"
COMPANY_MASTER_PATH = REPO_ROOT / "config" / "company" / "company_master.yaml"

EXPECTED_CLUSTERS = {
    "tw_hsinchu",
    "tw_tainan",
    "tw_taichung",
    "kr_yongin",
    "kr_icheon",
    "kr_pyeongtaek",
    "kr_cheongju",
    "jp_hiroshima",
    "jp_kitakami",
    "jp_yokkaichi",
    "us_boise",
    "sg_singapore",
    "my_penang_kulim",
    "cn_xian",
    "cn_wuxi",
    "cn_dalian",
}

FORBIDDEN_CAPACITY_KEYS = {"wspm", "wafer_capacity", "capacity", "utilization", "output_units"}


def test_fab_clusters_coordinates_bboxes_and_company_links() -> None:
    assert FAB_CLUSTERS_PATH.is_file(), f"Missing {FAB_CLUSTERS_PATH}"
    data = yaml.safe_load(FAB_CLUSTERS_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data.get("schema_version") == "1.0.0"

    company_data = yaml.safe_load(COMPANY_MASTER_PATH.read_text(encoding="utf-8"))
    valid_company_ids = {c["company_id"] for c in company_data["companies"]}

    clusters = data.get("clusters")
    assert isinstance(clusters, list)
    ids = [c.get("cluster_id") for c in clusters]
    assert len(ids) == len(set(ids)), "Duplicate cluster_id entries found"
    assert EXPECTED_CLUSTERS.issubset(set(ids))

    for cluster in clusters:
        cid = cluster["cluster_id"]
        assert not (FORBIDDEN_CAPACITY_KEYS & set(cluster.keys())), (
            f"Cluster {cid} must not contain synthetic capacity fields"
        )
        lat = float(cluster["lat"])
        lon = float(cluster["lon"])
        assert -90.0 <= lat <= 90.0
        assert -180.0 <= lon <= 180.0

        bbox = cluster["bbox"]
        assert bbox["min_lat"] < lat < bbox["max_lat"], f"Invalid lat bbox for {cid}"
        assert bbox["min_lon"] < lon < bbox["max_lon"], f"Invalid lon bbox for {cid}"

        assert isinstance(cluster["linked_company_ids"], list)
        for comp_id in cluster["linked_company_ids"]:
            assert comp_id in valid_company_ids, f"Cluster {cid} links unknown company_id {comp_id!r}"

        hazard = cluster["hazard_profile"]
        assert isinstance(hazard["seismic_monitor"], bool)
        assert isinstance(hazard["weather_monitor"], bool)
        assert float(hazard["min_magnitude_default"]) > 0
