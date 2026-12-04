"""Conservative metadata checks; never equate an index hit with scientific validity."""
from __future__ import annotations
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import re
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, unquote, urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET


@dataclass
class Result:
    identifier: str
    kind: str
    source: str
    status: str
    title: str | None = None
    title_match: str = "not_checked"
    alerts: list[str] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)
    detail: str = ""


class LookupFailure(Exception):
    def __init__(self, status: str, message: str):
        self.status = status
        super().__init__(message)


def normalize_doi(value: str) -> str:
    value = value.strip()
    if re.match(r"^https?://(?:dx\.)?doi\.org/", value, re.I):
        # Remove URL query/fragment before decoding literal DOI suffix characters.
        value = unquote(urlsplit(value).path[1:])
    else:
        value = re.sub(r"^doi:\s*", "", value, flags=re.I)
    if not re.fullmatch(r"10\.\d{4,9}/[^\s\x00-\x1f\x7f]+", value) or len(value) > 512:
        raise ValueError("Expected a DOI such as 10.1234/example")
    return value.lower()


def normalize_title(value: str) -> str:
    return " ".join("".join(c if c.isalnum() else " " for c in unicodedata.normalize("NFKC", value).casefold()).split())


def compare_title(expected: str | None, actual: str | None) -> str:
    if not expected or not actual:
        return "not_checked"
    return "match" if normalize_title(expected) == normalize_title(actual) else "different"


class Client:
    """Sequential requests, bounded responses, timeout, no credentials or document uploads."""
    def __init__(self, email: str | None = None, timeout: float = 15):
        self.email = email
        self.timeout = timeout
        self._last_request = 0.0

    def fetch(self, url: str) -> bytes:
        time.sleep(max(0.0, 0.5 - (time.monotonic() - self._last_request)))
        self._last_request = time.monotonic()
        ua = "OpenScienceGuard/0.1.1" + (f" (mailto:{self.email})" if self.email else "")
        try:
            with urlopen(Request(url, headers={"User-Agent": ua}), timeout=self.timeout) as response:
                data = response.read(4_000_001)
                if len(data) > 4_000_000:
                    raise LookupFailure("unavailable", "Response exceeded the size limit")
                return data
        except HTTPError as exc:
            if exc.code == 404:
                raise LookupFailure("not_found", "Identifier not found in this index") from exc
            raise LookupFailure("unavailable", f"Index returned HTTP {exc.code}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise LookupFailure("unavailable", "Network or timeout failure") from exc

    def crossref(self, doi: str) -> dict:
        query = "?" + urlencode({"mailto": self.email}) if self.email else ""
        data = json.loads(self.fetch("https://api.crossref.org/works/" + quote(doi, safe="") + query))
        return data["message"]

    def pubmed(self, pmid: str) -> bytes:
        if not self.email:
            raise LookupFailure("unavailable", "Supply --email for NCBI E-utilities requests")
        params = {"db": "pubmed", "id": pmid, "retmode": "xml", "tool": "openscience_guard", "email": self.email}
        return self.fetch("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?" + urlencode(params))


def check_reference(reference: dict, client: Client) -> Result:
    if not isinstance(reference, dict):
        return Result("", "unknown", "none", "invalid", detail="Reference must be an object")
    kind = reference.get("kind")
    raw = reference.get("id")
    expected = reference.get("title")
    if kind not in ("doi", "pmid") or not isinstance(raw, str) or (expected is not None and not isinstance(expected, str)):
        return Result(str(raw), str(kind), "none", "invalid", detail="Expected kind=doi or pmid, a string id and optional string title")
    source = "Crossref" if kind == "doi" else "PubMed"
    try:
        identifier = normalize_doi(raw) if kind == "doi" else raw.strip()
        if kind == "pmid" and not re.fullmatch(r"[1-9]\d{0,9}", identifier):
            raise ValueError("Expected a numeric PMID")
    except ValueError as exc:
        return Result(raw, kind, source, "invalid", detail=str(exc))
    result = Result(identifier, kind, source, "found")
    try:
        if kind == "doi":
            data = client.crossref(identifier)
            if not isinstance(data, dict) or normalize_doi(data.get("DOI", "")) != identifier:
                raise LookupFailure("unavailable", "Missing or inconsistent DOI in index response")
            titles = data.get("title") or []
            if not isinstance(titles, list):
                raise ValueError("Unexpected title field")
            result.title = titles[0] if titles and isinstance(titles[0], str) else None
            # updated-by describes updates TO the work. update-to describes the notice itself.
            for update in data.get("updated-by", []) or []:
                if not isinstance(update, dict):
                    continue
                typ = str(update.get("type", "")).casefold().replace(" ", "-")
                alert = {"retraction": "retraction_reported", "expression-of-concern": "expression_of_concern", "correction": "correction_reported"}.get(typ)
                if alert:
                    if alert not in result.alerts:
                        result.alerts.append(alert)
                    result.evidence.append({"field": "updated-by", "type": typ, "notice_doi": update.get("DOI"), "reported_by": update.get("source")})
            for update in data.get("update-to", []) or []:
                if isinstance(update, dict) and str(update.get("type", "")).casefold() == "retraction":
                    if "retraction_notice" not in result.alerts:
                        result.alerts.append("retraction_notice")
                    result.evidence.append({"field": "update-to", "type": "retraction", "target_doi": update.get("DOI")})
        else:
            xml = client.pubmed(identifier)
            # NCBI includes a DOCTYPE. ElementTree does not resolve external entities;
            # reject internal entity declarations to avoid entity expansion.
            if b"<!ENTITY" in xml.upper():
                raise ValueError("Unexpected XML entity declaration")
            root = ET.fromstring(xml)
            if root.tag != "PubmedArticleSet" or root.find(".//ERROR") is not None or root.find(".//Error") is not None:
                raise LookupFailure("unavailable", "Unexpected PubMed response")
            records = [r for r in root.findall("PubmedArticle") if r.findtext("./MedlineCitation/PMID") == identifier]
            records += [r for r in root.findall("PubmedBookArticle") if r.findtext("./BookDocument/PMID") == identifier]
            if not records:
                if len(root) == 0:
                    raise LookupFailure("not_found", "No matching PMID in PubMed")
                raise LookupFailure("unavailable", "PubMed response did not contain the requested PMID")
            record = records[0]
            title = record.find(".//ArticleTitle")
            result.title = "".join(title.itertext()) if title is not None else None
            types = {str(node.text).casefold() for node in record.findall(".//PublicationType")}
            for pubtype, alert in [("retracted publication", "retraction_reported"), ("retraction notice", "retraction_notice"), ("expression of concern", "expression_of_concern_notice"), ("published erratum", "correction_notice")]:
                if pubtype in types:
                    result.alerts.append(alert)
                    result.evidence.append({"field": "PublicationType", "value": pubtype})
            mapping = {"RetractionIn": "retraction_reported", "RetractionOf": "retraction_notice", "ExpressionOfConcernIn": "expression_of_concern", "ExpressionOfConcernFor": "expression_of_concern_notice", "ErratumIn": "correction_reported", "ErratumFor": "correction_notice"}
            for relation in record.findall(".//CommentsCorrections"):
                typ = relation.get("RefType", "")
                if typ in mapping:
                    if mapping[typ] not in result.alerts:
                        result.alerts.append(mapping[typ])
                    result.evidence.append({"field": "CommentsCorrections", "type": typ, "related_pmid": relation.findtext("PMID")})
        result.title_match = compare_title(expected, result.title)
        if expected and expected.strip() and not (result.title and result.title.strip()):
            result.title_match = "metadata_missing"
            result.alerts.append("title_metadata_missing")
        elif result.title_match == "different":
            result.alerts.append("title_mismatch_review")
        result.detail = "Metadata found; absence of alerts does not establish validity or non-retraction."
    except LookupFailure as exc:
        result.status, result.detail = exc.status, str(exc)
    except (ValueError, TypeError, KeyError, AttributeError, ET.ParseError):
        result.status, result.detail = "unavailable", "Malformed or unexpected index response"
    return result


def audit(references: list, client: Client, mode: str = "live") -> dict:
    if not isinstance(references, list):
        raise ValueError("Input must be a JSON array")
    if not references:
        raise ValueError("Input must contain at least one reference")
    if len(references) > 500:
        raise ValueError("At most 500 references per run")
    results = [asdict(check_reference(ref, client)) for ref in references]
    counts = {state: sum(r["status"] == state for r in results) for state in ("found", "not_found", "unavailable", "invalid")}
    return {"schema_version": "1.0", "tool_version": "0.1.1", "mode": mode, "checked_at_utc": datetime.now(timezone.utc).isoformat(), "summary": {"total": len(results), **counts, "with_alerts": sum(bool(r["alerts"]) for r in results)}, "results": results, "limitations": "Index metadata only. No claim verification, no medical advice, no proof of absence of retraction. Not-found may reflect index coverage."}
