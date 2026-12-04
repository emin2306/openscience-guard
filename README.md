# OpenScience Guard

**v0.1.1 — early-stage, independently reviewable reference audit toolkit**

Research teams using AI-assisted literature reviews need to distinguish an indexed reference from a verified scientific claim. OpenScience Guard checks explicit DOI and PMID identifiers against public metadata services, surfaces reported retractions and updates, compares supplied titles, and produces a machine-readable audit report. It is a small, model-independent Python library and CLI with no third-party runtime dependencies or paid API requirement.

## Installation and use

Requires Python 3.10+. From the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
openscience-guard examples/references.json --email YOUR_CONTACT_EMAIL --output report.json --strict
```

Use your real contact email. DOI-only checks work without it; PubMed checks require it for NCBI usage guidelines. The tool sends identifiers and, if supplied, your contact email to the relevant service. The titles you provide remain local. Do not submit confidential identifiers or patient information. Network access is required for live checks; no AI API key is needed.

Input is a non-empty array of objects with `kind` (`doi` or `pmid`), `id` (string), and optional `title` (string). Example:

```json
[{"kind":"doi","id":"10.1038/nature12373"}]
```

`--strict` returns exit code 1 when any reference is unresolved or has an alert, making it suitable for CI review gates. Input errors, including an empty array, return 2 without producing a report. By default the report is printed and reference-level issues do not change the exit code.

## Offline demonstration and tests

```sh
PYTHONPATH=src python3 examples/offline_demo.py
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The demonstration uses **synthetic** records and explicitly labels them as such. Tests use mocked or synthetic responses; they do not require live network access. These tests establish behavior for known cases, not real-world accuracy or comprehensive retraction recall. The included live example contains a deliberately mismatched title and invalid identifier to exercise review flags; it is not a clinical research dataset.

## Audit semantics

| Result | Interpretation |
|---|---|
| `found` | Requested identifier matched the index metadata. |
| `not_found` | This index reported no matching record; not proof of fabrication. |
| `unavailable` | Service, input coverage, or metadata response could not be evaluated. |
| `invalid` | Identifier or reference structure failed local validation. |

Alerts distinguish a reported retraction from a retraction notice, and can identify corrections, expressions of concern, and title differences. Evidence includes index fields and linked notice identifiers when available. Reports record the lookup source and retrieval time. Title comparison is normalized exact comparison; variants may need human review. When an expected title is supplied but a matching index record has no usable title, the result reports `metadata_missing` and raises a `title_metadata_missing` review alert. A title not supplied by the caller remains `not_checked`.

## Scope and limitations

- Crossref lookup is limited to Crossref-indexed DOIs. DataCite and other registries are not queried. A 404 does not prove a DOI is fake.
- Crossref and PubMed metadata may be incomplete, stale, or inconsistent. Retraction Watch records without linked notice DOIs may be absent from Crossref's REST responses. Absence of alerts is not evidence of non-retraction or scientific validity.
- This tool does not assess study design, factual claims, safety, drug efficacy, statistical validity, or clinical suitability; it does not provide medical advice.
- No scraping, full-text extraction, research-data upload, or model-based judgment is performed. There is no claim of external adoption, clinical validation, or institutional endorsement.
- Requests are sequential with a minimum interval, a timeout, and bounded response size. Retry failed requests later; do not bypass service rate limits.

## Sources and interoperability

- [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)
- [Crossref Retraction Watch integration](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/)
- [NCBI E-utilities reference](https://www.ncbi.nlm.nih.gov/books/NBK25499/)
- [PubMed XML documentation](https://www.ncbi.nlm.nih.gov/books/NBK3828/)

## Roadmap (not implemented)

Add DataCite support; optionally ingest the public Retraction Watch dataset; evaluate with a curated, openly licensed reference benchmark; introduce report schemas, a read-only MCP interface, and reproducible research-manifest checks. Prioritize independent validation and documented limitations over broad feature claims.

## Contributing

Report reproducible bugs, propose narrowly scoped improvements, and submit tests alongside changes. Never share confidential or personally identifiable research data in issues. See CONTRIBUTING.md.

Licensed under Apache-2.0. Review the license before using or distributing the code.
