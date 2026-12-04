import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from openscience_guard.core import Client, LookupFailure, audit, check_reference, normalize_doi
from openscience_guard.cli import main

DOI = "10.1234/example"
class Stub:
    def __init__(self, data=None, xml=None, failure=None):
        self.data = data if data is not None else {"DOI": DOI, "title": ["An Example: Study"]}
        self.xml = xml if xml is not None else b'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article><ArticleTitle>Example <i>Study</i></ArticleTitle></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>'
        self.failure = failure
    def crossref(self, doi):
        if self.failure: raise self.failure
        return self.data
    def pubmed(self, pmid):
        if self.failure: raise self.failure
        return self.xml

class CoreTests(unittest.TestCase):
    def doi(self, stub=None, **kwargs):
        return check_reference({"kind": "doi", "id": DOI, **kwargs}, stub or Stub())
    def pmid(self, stub=None):
        return check_reference({"kind": "pmid", "id": "123"}, stub or Stub())
    def test_normalize_url(self):
        self.assertEqual(normalize_doi("https://doi.org/10.1234/Example%2FTest"), "10.1234/example/test")
    def test_normalize_url_query_and_fragment(self):
        self.assertEqual(normalize_doi("https://doi.org/10.1234/Example?source=site#section"), DOI)
    def test_normalize_url_encoded_suffix(self):
        self.assertEqual(normalize_doi("https://dx.doi.org/10.1234/Name%3FPart%23Two?tracking=1"), "10.1234/name?part#two")
        self.assertEqual(normalize_doi("10.1234/Name?Part#Two"), "10.1234/name?part#two")
    def test_normalize_prefix(self):
        self.assertEqual(normalize_doi(" DOI: 10.1234/Example "), DOI)
    def test_invalid_doi(self):
        self.assertEqual(self.doi(id="not-a-doi").status, "invalid")
    def test_title_match(self):
        self.assertEqual(self.doi(title="an example study").title_match, "match")
    def test_title_difference(self):
        self.assertIn("title_mismatch_review", self.doi(title="other").alerts)
    def test_title_missing(self):
        result = self.doi(Stub(data={"DOI": DOI}), title="Other")
        self.assertEqual(result.status, "found")
        self.assertEqual(result.title_match, "metadata_missing")
        self.assertEqual(result.alerts, ["title_metadata_missing"])
    def test_title_blank_metadata(self):
        self.assertEqual(self.doi(Stub(data={"DOI": DOI, "title": ["   "]}), title="Other").title_match, "metadata_missing")
    def test_title_not_requested(self):
        self.assertEqual(self.doi(Stub(data={"DOI": DOI})).title_match, "not_checked")
    def test_found(self):
        self.assertEqual(self.doi().status, "found")
        self.assertFalse(self.doi().alerts)
    def test_retraction(self):
        r = self.doi(Stub(data={"DOI": DOI, "updated-by": [{"type":"retraction", "DOI":"10.1234/notice", "source":"retraction-watch"}]}))
        self.assertIn("retraction_reported", r.alerts)
        self.assertEqual(r.evidence[0]["notice_doi"], "10.1234/notice")
    def test_notice_not_retracted(self):
        r = self.doi(Stub(data={"DOI": DOI, "update-to": [{"type":"retraction", "DOI":"10.1234/target"}]}))
        self.assertEqual(r.alerts, ["retraction_notice"])
    def test_correction(self):
        self.assertIn("correction_reported", self.doi(Stub(data={"DOI": DOI, "updated-by":[{"type":"correction"}]})).alerts)
    def test_expression_of_concern(self):
        self.assertIn("expression_of_concern", self.doi(Stub(data={"DOI": DOI, "updated-by":[{"type":"expression-of-concern"}]})).alerts)
    def test_metadata_wrong_id(self):
        self.assertEqual(self.doi(Stub(data={"DOI":"10.1234/other"})).status,"unavailable")
    def test_not_found(self):
        self.assertEqual(self.doi(Stub(failure=LookupFailure("not_found","missing"))).status,"not_found")
    def test_network_failure(self):
        self.assertEqual(self.doi(Stub(failure=LookupFailure("unavailable","timeout"))).status,"unavailable")
    def test_malformed_metadata(self):
        self.assertEqual(self.doi(Stub(data={"DOI": DOI,"title": {"bad": 1}})).status,"unavailable")
    def test_pubmed_title_markup(self):
        self.assertEqual(self.pmid().title,"Example Study")
    def test_pubmed_retracted_publication(self):
        xml = b'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article><PublicationTypeList><PublicationType>Retracted Publication</PublicationType></PublicationTypeList></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>'
        self.assertIn("retraction_reported", self.pmid(Stub(xml=xml)).alerts)
    def test_pubmed_retraction_relation(self):
        xml = b'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><CommentsCorrectionsList><CommentsCorrections RefType="RetractionIn"><PMID>456</PMID></CommentsCorrections></CommentsCorrectionsList></MedlineCitation></PubmedArticle></PubmedArticleSet>'
        self.assertEqual(self.pmid(Stub(xml=xml)).evidence[0]["related_pmid"],"456")
    def test_pubmed_missing(self):
        self.assertEqual(self.pmid(Stub(xml=b'<PubmedArticleSet/>')).status,"not_found")
    def test_pubmed_error(self):
        self.assertEqual(self.pmid(Stub(xml=b'<ERROR>failure</ERROR>')).status,"unavailable")
    def test_pubmed_invalid_xml(self):
        self.assertEqual(self.pmid(Stub(xml=b'<broken')).status,"unavailable")
    def test_pubmed_requires_email(self):
        self.assertEqual(self.pmid(Client()).status,"unavailable")
    def test_invalid_pmid(self):
        self.assertEqual(check_reference({"kind":"pmid","id":"abc"},Stub()).status,"invalid")
    def test_invalid_input(self):
        self.assertEqual(check_reference(123,Stub()).status,"invalid")
    def test_audit_counts(self):
        r = audit([{"kind":"doi","id":DOI}, {}], Stub())
        self.assertEqual(r["summary"],{"total":2,"found":1,"not_found":0,"unavailable":0,"invalid":1,"with_alerts":0})
    def test_audit_requires_array(self):
        with self.assertRaises(ValueError): audit({}, Stub())
    def test_limit(self):
        with self.assertRaises(ValueError): audit([{}]*501, Stub())
    @patch("openscience_guard.core.urlopen")
    def test_http_404(self, fetch):
        fetch.side_effect = HTTPError("https://example.test",404,"missing",None,None)
        self.assertEqual(self.doi(Client()).status,"not_found")
    @patch("openscience_guard.core.urlopen")
    def test_http_429(self, fetch):
        fetch.side_effect = HTTPError("https://example.test",429,"rate limit",None,None)
        self.assertEqual(self.doi(Client()).status,"unavailable")
    @patch("openscience_guard.core.urlopen")
    def test_http_network_error(self, fetch):
        fetch.side_effect = URLError("offline")
        self.assertEqual(self.doi(Client()).status,"unavailable")
    def test_empty_audit(self):
        with self.assertRaisesRegex(ValueError, "at least one reference"):
            audit([], Stub())
    def test_cli_empty(self):
        with tempfile.TemporaryDirectory() as d:
            p,o = Path(d)/"input.json",Path(d)/"report.json"
            p.write_text("[]")
            self.assertEqual(main([str(p), "--output", str(o), "--strict"]), 2)
            self.assertFalse(o.exists())
    @patch("openscience_guard.cli.Client")
    def test_cli_strict_missing_title(self, client):
        client.return_value = Stub(data={"DOI": DOI})
        with tempfile.TemporaryDirectory() as d:
            p,o = Path(d)/"input.json",Path(d)/"report.json"
            p.write_text(json.dumps([{"kind": "doi", "id": DOI, "title": "Expected"}]))
            self.assertEqual(main([str(p), "--output", str(o), "--strict"]), 1)
            report = json.loads(o.read_text())
            self.assertEqual(report["results"][0]["title_match"], "metadata_missing")
            self.assertEqual(report["summary"]["with_alerts"], 1)
    def test_cli_strict(self):
        with tempfile.TemporaryDirectory() as d:
            p,o = Path(d)/"input.json",Path(d)/"report.json"
            p.write_text('[{"kind":"doi","id":"invalid"}]')
            self.assertEqual(main([str(p),"--output",str(o),"--strict"]),1)
            self.assertEqual(json.loads(o.read_text())["summary"]["invalid"],1)

if __name__ == "__main__": unittest.main()
