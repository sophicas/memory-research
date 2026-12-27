# Natural Earth `1:50m` Admin-0 Countries — Provenance Record

- **File:** `assets/geo/ne_50m_admin_0_countries.geojson`
- **Dataset:** Natural Earth `1:50m` Cultural Vectors — Admin 0 – Countries
- **Source URL:** `https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson`
- **Download Date (UTC):** `2026-12-27`
- **Size:** `~3.0 MB` (3,145,728 bytes class; verify exact byte count via `ls -la`)
- **Feature Count:** `242` (`FeatureCollection`)
- **SHA-256 Checksum:** `3e458fc036ad0a66411f2c1e6cac49c5d7bfb81cb1123bc513b22511a2b7fdeb`
- **License:** **Public Domain** (Natural Earth — free for personal, educational, and commercial use; no permission needed)
- **Attribution:** `Made with Natural Earth. Free vector and raster map data @ naturalearthdata.com.`

## Key Entity Verification

**Canonical GeoJSON Join Key:** Always join `config/geography/entities.yaml` to `assets/geo/ne_50m_admin_0_countries.geojson` on **`ADM0_A3`** (with `ISO_A3_EH` fallback). **Never join on `ISO_A2`:** Natural Earth `1:50m` uses `ISO_A2="CN-TW"` for Taiwan (whose `ADM0_A3` and `ISO_A3` are both `TWN`) and `ISO_A2="-99"` / `ISO_A3="-99"` for France (whose `ADM0_A3` and `ISO_A3_EH` are `FRA`).

Verified directly against `assets/geo/ne_50m_admin_0_countries.geojson`:

| Economy | Present? | Verified `ADM0_A3` / Name | Display & Join Note |
|---|---|---|---|
| China (Mainland) | Yes | `CHN` (`China`) | Strictly distinct from HK, MO, TW |
| Hong Kong SAR | Yes | `HKG` (`Hong Kong`) | Small-economy table fallback recommended |
| Macau SAR | Yes | `MAC` (`Macao`) | Small-economy table fallback recommended |
| Taiwan | Yes | `TWN` (`Taiwan`) | Join on `ADM0_A3="TWN"` (Natural Earth sets `ISO_A2="CN-TW"`); strictly distinct from Mainland China |
| Singapore | Yes | `SGP` (`Singapore`) | Small-economy table fallback recommended |
| Republic of Korea | Yes | `KOR` (`South Korea`) | Direct map polygon |
| Japan | Yes | `JPN` (`Japan`) | Direct map polygon |
| United States | Yes | `USA` (`United States of America`) | Direct map polygon |
| Germany / Netherlands / France | Yes | `DEU`, `NLD`, `FRA` | Individual EU members; never sum with `EU_AGG` (France has `ISO_A2="-99"`, `ISO_A3="-99"`) |

**Non-mappable entities** (`World`, `Areas, nes`, `Confidential`, `EU_AGG`) are intentionally **not** drawn as polygons and must appear in the dedicated side rail below the map (`config/geography/entities.yaml`).

## Verification Command

```bash
sha256sum assets/geo/ne_50m_admin_0_countries.geojson
```

Expected output:
```text
3e458fc036ad0a66411f2c1e6cac49c5d7bfb81cb1123bc513b22511a2b7fdeb  assets/geo/ne_50m_admin_0_countries.geojson
```
