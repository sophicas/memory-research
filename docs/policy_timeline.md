# Policy and export-controls timeline

The timeline is a normalized view of selected official publications. It is
available through `memory_intel.orchestration.policy.load_policy(root)`, where
`root` is the application data directory. A refresh is explicit:

```text
python scripts/refresh_policy.py --allow-live
```

The refresh writes immutable source responses below `data/raw/<source>/<vintage>/`
and an active normalized file below `data/policy/`. Runtime data is ignored by
Git. It never changes `config/app.yaml` or any ingestion gate.

## Contract

`load_policy` returns a dictionary with `vintage`, `data_label`,
`is_synthetic`, `policy`, `unavailable`, and `scope_note`. Each policy record
has an ISO publication `date`, a display `title`, a first-party `link`, source
and request provenance, `jurisdiction`, `document_id`, `event_type`, and tags.
`is_synthetic` is always false. If no valid local file exists, the function
returns an empty `UNAVAILABLE` contract and does not make a network request.

`REAL_PARTIAL` means that at least one selected official source returned HTTP
200 and was parsed. It does not mean that the timeline is complete or that an
event changed a specific product, company, destination, or shipment.

## Feeds and event selection

- **European Union** uses the Publications Office SPARQL endpoint over CELEX
  records. Publication dates are read from the linked Official Journal resource.
  The selected set covers Regulation (EU) 2021/821 (dual-use recast), its
  selected 2023–2025 list amendments, and the European Chips Act (Regulation
  (EU) 2023/1781). Each item links to its EUR-Lex CELEX text.
- **Netherlands** uses the official `repository.overheid.nl` SRU feed. Only
  Gazette records whose title contains `geavanceerde productieapparatuur voor
  halfgeleiders` are included. The selected records are `stcrt-2023-18212`,
  `stcrt-2024-29008`, `stcrt-2025-1894`, and `stcrt-2025-38653`.
- **Republic of Korea** uses dated releases from the Ministry of Trade,
  Industry and Resources. These are tagged `context-only` because a ministry
  release about cooperation or coordination is not itself a new legal
  restriction.
- **United States** attempts the official Federal Register API with the BIS
  agency filter and semiconductor term. If the official endpoint cannot be
  reached with HTTP 200, the source is listed in `unavailable`; no search
  snippets, mirrors, or inferred Federal Register rows are substituted.

## Interpretation limits

Publication date is not the same as signature, effective date, or first date
of enforcement. A dual-use annex amendment may affect many technologies and
requires reading the linked legal text to determine whether a memory product or
manufacturing tool is in scope. The timeline contains no shipment values and
cannot establish compliance obligations. It is an analytical aid and not legal
advice.
