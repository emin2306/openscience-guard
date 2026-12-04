"""Synthetic, deterministic metadata demonstration; never a live API check."""
import json
from openscience_guard.core import audit, LookupFailure

class FixtureClient:
    def crossref(self, doi):
        records = {
            "10.1234/example-a": {"DOI": "10.1234/example-a", "title": ["Example A"]},
            "10.1234/example-b": {"DOI": "10.1234/example-b", "title": ["Example B"], "updated-by": [{"type": "retraction", "DOI": "10.1234/notice", "source": "synthetic"}]},
        }
        if doi not in records:
            raise LookupFailure("not_found", "Synthetic missing record")
        return records[doi]
    def pubmed(self, pmid):
        return b'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article><ArticleTitle>Example C</ArticleTitle><PublicationTypeList><PublicationType>Retracted Publication</PublicationType></PublicationTypeList></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>'

if __name__ == "__main__":
    print(json.dumps(audit([
        {"kind":"doi", "id":"10.1234/example-a", "title":"Example A"},
        {"kind":"doi", "id":"10.1234/example-b", "title":"Different title"},
        {"kind":"doi", "id":"10.1234/missing"},
        {"kind":"pmid", "id":"123"},
        {"kind":"doi", "id":"invalid"},
    ], FixtureClient(), mode="synthetic_demo"), indent=2))
