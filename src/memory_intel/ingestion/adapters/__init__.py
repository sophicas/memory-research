"""Concrete source adapters for trade, FX, RSS, and X API v2."""

from memory_intel.ingestion.adapters.fx import BISFxAdapter, ECBFxAdapter
from memory_intel.ingestion.adapters.rss import (
    OECDSemiRSSAdapter,
    RSSFeedAdapter,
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

__all__ = [
    "BISFxAdapter",
    "ChinaGACCAdapter",
    "ECBFxAdapter",
    "EurostatComextAdapter",
    "HongKongCensusAdapter",
    "JapanEStatAdapter",
    "KoreaCustomsAdapter",
    "OECDSemiRSSAdapter",
    "RSSFeedAdapter",
    "SEMIRSSAdapter",
    "SIARSSAdapter",
    "SingaporeStatAdapter",
    "TaiwanCustomsAdapter",
    "UNComtradeAdapter",
    "USCensusAdapter",
    "WSTRSSAdapter",
    "XApiV2Adapter",
]
