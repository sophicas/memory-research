"""Offline unit tests for configurable EU reporter resolution in rich.py."""
import pytest

from memory_intel.orchestration.history import REPORTERS as EU27_REPORTERS
from memory_intel.orchestration.rich import (
    DEFAULT_EU_REPORTERS,
    refresh_eu,
    resolve_eu_reporters,
)
from memory_intel.orchestration.rich import (
    EU27_REPORTERS as RICH_EU27_REPORTERS,
)


def test_default_reporters_backward_compatible():
    resolved = resolve_eu_reporters()
    assert resolved == ["DE", "NL", "IE", "FR", "IT", "AT"]
    assert resolved == list(DEFAULT_EU_REPORTERS)
    # Returned list must be a copy so callers cannot mutate module constant.
    resolved.append("ES")
    assert resolve_eu_reporters() == list(DEFAULT_EU_REPORTERS)


def test_eu_all_reuses_canonical_eu27_list():
    assert RICH_EU27_REPORTERS is EU27_REPORTERS
    resolved = resolve_eu_reporters(eu_all=True)
    assert len(resolved) == 27
    assert resolved == list(EU27_REPORTERS)
    assert set(DEFAULT_EU_REPORTERS).issubset(resolved)


def test_custom_reporters_normalizes_and_deduplicates():
    assert resolve_eu_reporters(["de", " NL ", "de", "es"]) == ["DE", "NL", "ES"]


def test_resolve_eu_reporters_rejects_invalid_inputs():
    with pytest.raises(ValueError, match="not both"):
        resolve_eu_reporters(["DE"], eu_all=True)
    with pytest.raises(ValueError, match="must not be empty"):
        resolve_eu_reporters([])
    with pytest.raises(ValueError, match="Unsupported EU member-state"):
        resolve_eu_reporters(["DE", "EU27_2020"])
    with pytest.raises(ValueError, match="Unsupported EU member-state"):
        resolve_eu_reporters(["US"])


def test_refresh_eu_validates_reporters_before_io(tmp_path):
    with pytest.raises(ValueError, match="Unsupported EU member-state"):
        refresh_eu(
            tmp_path,
            allow_wave1_keyless=True,
            products=["854232"],
            reporters=["EU27_2020"],
        )
