# Release preparation and deployment

[Documentation](../README.md) · [Project home](../../README.md)

## Private dashboard

Develop locally on port 8081. For release checks, run this command on a trusted computer with an authorised Google Cloud CLI account. Open http://127.0.0.1:8082/ while the proxy runs. Stop it with Ctrl+C. Both localhost links require a running process.

```sh
gcloud run services proxy memory-intel-dashboard --project=zeta-scene-517402-f4 --region=asia-southeast1 --port=8082
```

The [Cloud Run endpoint](https://memory-intel-dashboard-469785268544.asia-southeast1.run.app) requires authenticated requests. Keep anonymous invocation disabled.

## Credential names

Stored only in gitignored `.env` (`chmod 600`) and encrypted **GitHub Actions Repository Secrets** (`sophicas/memory-research`):

`BEA_API_KEY`, `BLS_API_KEY`, `BOT_EXCHANGE_RATE_API_TOKEN`, `BOT_STATISTICS_API_TOKEN`, `DE_GENESIS_API_TOKEN`, `EIA_API_KEY`, `FINNHUB_API_KEY`, `FRED_API_KEY`, `GNEWS_API_KEY`, `JAPAN_ESTAT_APP_ID`, `JP_EDINET_API_KEY`, `KR_DART_API_KEY`, `MARKETAUX_API_KEY`, `MX_INEGI_API_TOKEN`, `SEC_USER_AGENT`, `UN_COMTRADE_API_KEY`, `USITC_DATAWEB_API_KEY` *(expires 2027-01-12)*, `US_CENSUS_API_KEY`, `WTO_API_KEY`.

## Preparing deployment data on GitHub Actions

The manual `data.yml` workflow runs on main. It requires the Census, e-Stat,
SEC, DART, EDINET, FRED and dedicated MEMORY_ARTIFACT_KEY secrets. It never
requests Comtrade credentials. Keep the corresponding 64-character random
hex encryption key in a private file outside the deployment checkout, mode
0600. Transfer it through an approved private channel once. Never paste it
into a command line, issue or run input.

```bash
gh workflow run data.yml --ref main -f mode=smoke -f end=2026-10
gh workflow run data.yml --ref main -f mode=release -f end=2026-10
```

Smoke checks a single month without uploading data. Release defaults to January 2022. Use `-f start=2013-01` to request US history from 2013 and Japan from 2017. A release checks every applicable month for each reporter separately, refreshes financial context, policy and disclosures,
and checks coverage. The last supported Japanese table year is 2026.
For a retry, append `-f resume=RUN_ID` using a prior encrypted checkpoint or
release. Reuse only runs fully contained in the requested period. The staged folder receives a new vintage on resume. A hard runner
timeout can prevent checkpoint upload. Omit resume to regenerate all months.
Only encrypted archives are uploaded, with 30-day retention. The deployment
host retains the existing EU history, CN8, snapshot and Python vendor baseline.
Updates to those inputs are outside this workflow.

On the populated deployment host, use a successful release run at the checked
out main commit. The staging script uses gh, GnuPG, the existing Python
environment, and the private file at `$HOME/.memory-research-artifact-key`
(or MEMORY_KEY_FILE). It builds a disposable directory without updating the
VM's active data pointers. Use that directory as the Cloud Run source. Keep
a private copy of the encrypted release for rollback beyond artifact expiry.

```bash
set -euo pipefail
git pull --ff-only origin main
source .venv/bin/activate
BUNDLE=$(bash scripts/stage_release.sh "$RUN_ID")
test -f "$BUNDLE/data/national/active.txt"
```

## Cloud Run Bundle & Deploy

The builder recomputes USD coverage across the active context and disclosure
records. It stops before creating the output if any monetary fact lacks a
finite USD comparison. New contexts with embedded rates need no extra file.
For older snapshots, the builder preserves the approved data/financial_fx.json
if present. To supply the file externally, use `--financial-fx` or set
`MEMORY_FINANCIAL_FX` before staging. For production 00045, use the checked
reference below while the artifact remains available.

```bash
FX_DIR=$(mktemp -d)
gh run download 53169513428 --repo sophicas/memory-research --name financial-fx --dir "$FX_DIR"
export MEMORY_FINANCIAL_FX="$FX_DIR/financial_fx.json"
```

The builder checks the SHA-256 pin before copying the file. An expired
artifact can be replaced by a retained copy with the same digest. A later
reference needs a new coverage review and digest update. Keep the original
production data and rollback bundle unchanged.

```bash
python3 scripts/prepare_cloud_run_bundle.py --output /tmp/memory-intel-cloudrun-bundle-ui
# Ensure vendor/ contains Linux Python 3.13 wheels before --no-build deploy
gcloud alpha run deploy memory-intel-dashboard \
  --project=zeta-scene-517402-f4 \
  --source /tmp/memory-intel-cloudrun-bundle-ui \
  --region asia-southeast1 \
  --base-image=python313 --no-build --run-upload \
  --memory=2Gi --cpu=1 --concurrency=20 \
  --no-traffic --tag=candidate \
  --set-env-vars=PYTHONPATH=./vendor:. --quiet
```

`prepare_cloud_run_bundle.py` writes a root-anchored `.gcloudignore` excluding `.git/`, `.env*`, `node_modules/`, `/data/raw/`, `/data/backups/`, and `/data/asia/` (restricted UN Comtrade vintages).
