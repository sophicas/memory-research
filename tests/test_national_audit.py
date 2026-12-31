import pytest

from memory_intel.orchestration.national_audit import validate_world, world_totals


def reconcile(observed, world=None):
    base = dict(month="2026-09", reporter="JP", source_id="trade_jp_estat",
                flow="export", valuation="FOB")
    panel = [dict(base, native_currency="JPY", native_value=observed, hs6="854232")]
    detail = [dict(base, currency="JPY", native_code="854232911")]
    other = dict(detail[0], partner_name="Asia", amount=9999)
    excluded = [other]
    if world is not None:
        excluded.append(dict(other, partner_name="000_世界", amount=world))
    return panel, detail, excluded


@pytest.mark.parametrize("observed,world,status", [
    (0, 0, "both_zero"), (1, 0, "zero_world_mismatch"), (0, None, "world_unavailable"),
    (99, 100, "within_tolerance"), (101, 100, "within_tolerance"), (102, 100, "outside_tolerance"),
])
def test_world_status_and_gate(observed, world, status):
    panel, detail, excluded = reconcile(observed, world)
    checks = world_totals(panel, detail, excluded)
    assert len(checks) == 1 and checks[0]["status"] == status
    assert checks[0]["world"] == world
    if not world:
        assert checks[0]["relative_error"] is None
    stats = dict(world_checks=checks)
    if status in ("zero_world_mismatch", "outside_tolerance"):
        with pytest.raises(ValueError, match="reconciliation failed"):
            validate_world(stats, panel)
    else:
        assert validate_world(stats, panel) == ("unverifiable" if world is None else "verified")
    assert validate_world({}) == "legacy_unverified"


def test_world_children_and_aggregate_overlap():
    panel, detail, excluded = reconcile(100, 40)
    detail.append(dict(detail[0], native_code="854232921"))
    assert world_totals(panel, detail, excluded)[0]["status"] == "world_detail_incomplete"
    excluded.append(dict(excluded[-1], native_code="854232921", amount=60))
    assert world_totals(panel, detail, excluded)[0]["world"] == 100
    excluded.append(dict(excluded[-1], native_code="854232", amount=100))
    checks = world_totals(panel, detail, excluded)
    assert checks[0]["world"] == 100
    with pytest.raises(ValueError, match="differs"):
        validate_world(dict(world_checks=checks), [dict(panel[0], native_value=90)])
    with pytest.raises(ValueError, match="Ambiguous"):
        world_totals(panel, detail, excluded + [excluded[-1]])
