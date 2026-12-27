"""Source ingestion infrastructure, guards, rate limiting, and adapters."""

from memory_intel.ingestion.base import BaseSourceAdapter, FetchResult, SourceConfig
from memory_intel.ingestion.errors import (
    AdapterFetchError,
    BlockedSourceError,
    GateNotApprovedError,
    IngestionError,
    RateLimitError,
    RawArtifactExistsError,
)
from memory_intel.ingestion.rate_limiter import RateLimiter
from memory_intel.ingestion.raw_writer import RawArtifactMetadata, RawArtifactRef, RawArtifactWriter
from memory_intel.ingestion.registry import (
    AdapterRegistry,
    build_default_registry,
    load_app_config,
    load_source_configs,
)
from memory_intel.ingestion.retry import (
    RetryPolicy,
    compute_backoff_delay,
    parse_retry_after,
    redact_url_query,
)
from memory_intel.ingestion.xml_utils import safe_parse_xml

__all__ = [
    "AdapterFetchError",
    "AdapterRegistry",
    "BaseSourceAdapter",
    "BlockedSourceError",
    "FetchResult",
    "GateNotApprovedError",
    "IngestionError",
    "RateLimitError",
    "RateLimiter",
    "RawArtifactExistsError",
    "RawArtifactMetadata",
    "RawArtifactRef",
    "RawArtifactWriter",
    "RetryPolicy",
    "SourceConfig",
    "build_default_registry",
    "compute_backoff_delay",
    "load_app_config",
    "load_source_configs",
    "parse_retry_after",
    "redact_url_query",
    "safe_parse_xml",
]
