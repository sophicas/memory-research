"""Source YAML loader and adapter registry mapping source_id -> adapter class."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from memory_intel.ingestion.base import BaseSourceAdapter, SourceConfig
from memory_intel.schema_utils import REPO_ROOT

DEFAULT_CONFIG_DIR = REPO_ROOT / "config"
DEFAULT_SOURCES_DIR = DEFAULT_CONFIG_DIR / "sources"
DEFAULT_APP_CONFIG_PATH = DEFAULT_CONFIG_DIR / "app.yaml"


def load_app_config(app_yaml_path: Path = DEFAULT_APP_CONFIG_PATH) -> dict[str, Any]:
    """Load ``config/app.yaml`` as a dictionary."""
    data = yaml.safe_load(app_yaml_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping in {app_yaml_path}")
    return data


def load_source_configs(sources_dir: Path = DEFAULT_SOURCES_DIR) -> dict[str, SourceConfig]:
    """Load all source YAML files under ``config/sources/**/*.yaml`` keyed by ``source_id``."""
    configs: dict[str, SourceConfig] = {}
    for path in sorted(sources_dir.rglob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or "source_id" not in raw:
            raise ValueError(f"Invalid source config YAML: {path}")
        cfg = SourceConfig.from_dict(raw)
        if cfg.source_id in configs:
            raise ValueError(f"Duplicate source_id {cfg.source_id!r} in {path}")
        configs[cfg.source_id] = cfg
    return configs


class AdapterRegistry:
    """Registry connecting loaded ``SourceConfig`` objects to adapter classes."""

    def __init__(
        self,
        configs: Mapping[str, SourceConfig] | None = None,
        app_config: Mapping[str, Any] | None = None,
    ) -> None:
        self.configs: dict[str, SourceConfig] = (
            dict(configs) if configs is not None else load_source_configs()
        )
        self.app_config: dict[str, Any] = (
            dict(app_config) if app_config is not None else load_app_config()
        )
        self._adapters: dict[str, type[BaseSourceAdapter]] = {}

    def register(self, source_id: str, adapter_cls: type[BaseSourceAdapter]) -> None:
        """Register an adapter class for ``source_id``."""
        if not issubclass(adapter_cls, BaseSourceAdapter):
            raise TypeError(f"{adapter_cls!r} must inherit from BaseSourceAdapter")
        self._adapters[source_id] = adapter_cls

    def get_source_config(self, source_id: str) -> SourceConfig:
        if source_id not in self.configs:
            raise KeyError(f"Unknown source_id: {source_id!r}")
        return self.configs[source_id]

    def get_adapter_class(self, source_id: str) -> type[BaseSourceAdapter]:
        if source_id not in self._adapters:
            raise KeyError(f"No adapter registered for source_id: {source_id!r}")
        return self._adapters[source_id]

    def create_adapter(self, source_id: str, **kwargs: Any) -> BaseSourceAdapter:
        """Instantiate the registered adapter for ``source_id``."""
        config = self.get_source_config(source_id)
        adapter_cls = self.get_adapter_class(source_id)
        kwargs.setdefault("app_config", self.app_config)
        return adapter_cls(config, **kwargs)

    def list_source_ids(self) -> list[str]:
        return sorted(self.configs.keys())

    def list_registered_adapters(self) -> list[str]:
        return sorted(self._adapters.keys())


def build_default_registry(
    *,
    sources_dir: Path = DEFAULT_SOURCES_DIR,
    app_yaml_path: Path = DEFAULT_APP_CONFIG_PATH,
) -> AdapterRegistry:
    """Build an ``AdapterRegistry`` populated with all trade, FX, RSS, X, and keyless context adapters."""
    from memory_intel.ingestion.adapters.context_keyless import (
        BOJFxAdapter,
        CBSStatLineAdapter,
        GLEIFLeiAdapter,
        OpenDOSMMacroAdapter,
        OpenMeteoRiskAdapter,
        StatCanMacroAdapter,
        UKHMRCTariffAdapter,
        USGSSeismicRiskAdapter,
    )
    from memory_intel.ingestion.adapters.fx import BISFxAdapter, CBCFxAdapter, ECBFxAdapter
    from memory_intel.ingestion.adapters.rss import (
        OECDSemiRSSAdapter,
        SEMIRSSAdapter,
        SIARSSAdapter,
        WSTRSSAdapter,
    )
    from memory_intel.ingestion.adapters.trade import (
        ChinaGACCAdapter,
        EurostatComextAdapter,
        HongKongCensusAdapter,
        JapanEStatAdapter,
        KoreaCustomsAdapter,
        SingaporeStatAdapter,
        TaiwanCustomsAdapter,
        UNComtradeAdapter,
        USCensusAdapter,
    )
    from memory_intel.ingestion.adapters.x_api_v2 import XApiV2Adapter

    registry = AdapterRegistry(
        configs=load_source_configs(sources_dir),
        app_config=load_app_config(app_yaml_path),
    )

    for cls in (
        UNComtradeAdapter,
        USCensusAdapter,
        EurostatComextAdapter,
        KoreaCustomsAdapter,
        JapanEStatAdapter,
        TaiwanCustomsAdapter,
        ChinaGACCAdapter,
        HongKongCensusAdapter,
        SingaporeStatAdapter,
        ECBFxAdapter,
        CBCFxAdapter,
        BISFxAdapter,
        BOJFxAdapter,
        OpenDOSMMacroAdapter,
        CBSStatLineAdapter,
        UKHMRCTariffAdapter,
        StatCanMacroAdapter,
        USGSSeismicRiskAdapter,
        GLEIFLeiAdapter,
        OpenMeteoRiskAdapter,
        OECDSemiRSSAdapter,
        SEMIRSSAdapter,
        SIARSSAdapter,
        WSTRSSAdapter,
        XApiV2Adapter,
    ):
        registry.register(cls.source_id, cls)

    return registry
