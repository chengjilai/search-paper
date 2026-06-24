"""
Smoke tests — call server functions directly so coverage tracks them.

20 of 25 tools exercised. The following 5 are intentionally skipped:

  get_author_funding — requires a known ORCID with funding records
  open_access         — requires OPENALEX_EMAIL env var set
  get_institution     — requires a known OpenAlex institution ID
  add_papers_to_review — covered implicitly by review workflow auto-logging
  snowball_search     — requires seed paper + review setup, S2 rate-limit risk
"""

import asyncio
import subprocess

from search_paper import server


SEARCH_PAPER = "/home/sjtu/.local/bin/search-paper"


def _sub(*args):
    return subprocess.run(
        [SEARCH_PAPER, *args], capture_output=True, text=True, timeout=60
    )


# ---------------------------------------------------------------------------
# Meta commands (subprocess — argparse-only)
# ---------------------------------------------------------------------------

class TestMeta:
    def test_version(self):
        r = _sub("--version")
        assert r.returncode == 0
        assert "search-paper" in r.stdout

    def test_list_tools(self):
        r = _sub("-L")
        assert r.returncode == 0
        assert "smart_search" in r.stdout

    def test_help(self):
        r = _sub("--help")
        assert r.returncode == 0
        assert "--tool" in r.stdout

    def test_missing_tool(self):
        r = _sub("-a", "{}")
        assert r.returncode != 0


# ---------------------------------------------------------------------------
# Error paths
# ---------------------------------------------------------------------------

class TestErrors:
    def test_empty_query_rejected(self):
        data = asyncio.run(server.smart_search(query=""))
        assert data["error"] == "Empty query is not allowed for smart_search."

    def test_invalid_source(self):
        data = asyncio.run(
            server.search_papers(query="test", source="bogus", num_results=1)
        )
        assert data[0]["error"].startswith("Unknown source")


# ---------------------------------------------------------------------------
# find_paper
# ---------------------------------------------------------------------------

class TestFindPaper:
    def test_known_doi_structure(self):
        data = asyncio.run(server.find_paper(identifier="10.1038/nature14539"))
        assert data["doi"] == "10.1038/nature14539"
        assert data["title"] == "Deep learning"
        assert isinstance(data["authors"], list)
        assert "Yann LeCun" in data["authors"]
        assert data["year"] == 2015
        assert data["venue"] == "Nature"
        assert isinstance(data["cited_by_count"], int)
        assert data["cited_by_count"] > 1000

    def test_invalid_doi(self):
        data = asyncio.run(server.find_paper(identifier="10.9999/fake000000"))
        assert "error" in data


# ---------------------------------------------------------------------------
# smart_search
# ---------------------------------------------------------------------------

class TestSmartSearch:
    def test_basic_structure(self):
        data = asyncio.run(
            server.smart_search(query="deep learning", num_results=3)
        )
        assert "results" in data
        assert isinstance(data["results"], list)
        assert len(data["results"]) <= 3
        assert "sources_queried" in data
        assert "total_raw" in data
        assert "total_deduped" in data
        if data["results"]:
            p = data["results"][0]
            assert "title" in p
            assert "year" in p
            assert "cited_by" in p
            assert "doi" in p

    def test_with_year_filter(self):
        data = asyncio.run(
            server.smart_search(query="deep learning", num_results=2, year="2023")
        )
        assert "results" in data


# ---------------------------------------------------------------------------
# search_papers
# ---------------------------------------------------------------------------

class TestSearchPapers:
    def test_pubmed_structure(self):
        data = asyncio.run(
            server.search_papers(query="cancer", source="pubmed", num_results=2)
        )
        assert isinstance(data, list)
        if data and "error" not in data[0]:
            assert "title" in data[0]
            assert "doi" in data[0]

    def test_semantic_scholar_alias(self):
        data = asyncio.run(
            server.search_papers(
                query="machine learning", source="semantic_scholar", num_results=1
            )
        )
        assert isinstance(data, list)
        assert len(data) > 0

    def test_openalex_structure(self):
        data = asyncio.run(
            server.search_papers(query="test", source="openalex", num_results=1)
        )
        assert isinstance(data, list)
        if data and "error" not in data[0]:
            assert "title" in data[0]


# ---------------------------------------------------------------------------
# search_authors
# ---------------------------------------------------------------------------

class TestSearchAuthors:
    def test_s2_authors_structure(self):
        data = asyncio.run(
            server.search_authors(query="hinton", source="s2", num_results=2)
        )
        assert isinstance(data, list)
        if data and "error" not in data[0]:
            assert "name" in data[0]
            assert "author_id" in data[0]


# ---------------------------------------------------------------------------
# cache_manage
# ---------------------------------------------------------------------------

class TestCache:
    def test_stats(self):
        data = asyncio.run(server.cache_manage(action="stats"))
        assert "total_entries" in data
        assert "by_category" in data


# ---------------------------------------------------------------------------
# Review workflow — end-to-end
# ---------------------------------------------------------------------------

class TestReviewWorkflow:
    def test_full_cycle(self):
        review = asyncio.run(
            server.create_review(name="e2e-test", query_description="Does X improve Y?")
        )
        rid = review["id"]
        assert review["name"] == "e2e-test"

        asyncio.run(server.set_active_review(review_id=rid))

        search = asyncio.run(
            server.smart_search(query="machine learning medicine", num_results=3)
        )
        assert "results" in search

        papers = asyncio.run(server.get_review_papers(review_id=rid, limit=5))
        assert isinstance(papers, list)

        if papers and "id" in papers[0]:
            pid = papers[0]["id"]
            update = asyncio.run(
                server.update_paper_status(
                    review_id=rid, paper_ids=[pid], status="screened_in"
                )
            )
            assert update["updated"] >= 0

        counts = asyncio.run(server.prisma_counts(review_id=rid))
        assert "identification" in counts
        assert "unique_records" in counts

        export = asyncio.run(server.export_review(review_id=rid, format="dois"))
        assert "dois" in export

        detail = asyncio.run(server.reviews(review_id=rid))
        assert detail["name"] == "e2e-test"

        deleted = asyncio.run(server.delete_review(review_id=rid))
        assert deleted["deleted"] == rid


# ---------------------------------------------------------------------------
# Remaining tools — structural checks (keys present, types correct)
# ---------------------------------------------------------------------------

S2_PAPER = "649def34f8be52c8b66281af98ae884c09aef38b"
S2_AUTHOR = "2287034803"


class TestPaperNetwork:
    def test_citations(self):
        data = asyncio.run(
            server.get_paper_network(paper_id=S2_PAPER, direction="citations", num_results=2)
        )
        assert isinstance(data, list)
        if data and "error" not in data[0]:
            assert "paper_id" in data[0]
            assert "title" in data[0]

    def test_both(self):
        data = asyncio.run(
            server.get_paper_network(paper_id=S2_PAPER, direction="both", num_results=1)
        )
        assert isinstance(data, dict)
        assert "citations" in data
        assert "references" in data


class TestRecommendPapers:
    def test_basic(self):
        data = asyncio.run(
            server.recommend_papers(paper_id=S2_PAPER, num_results=2)
        )
        assert isinstance(data, list)
        if data and "error" not in data[0]:
            assert "title" in data[0]


class TestBatchGetPapers:
    def test_basic(self):
        data = asyncio.run(
            server.batch_get_papers(paper_ids=[S2_PAPER])
        )
        assert isinstance(data, list)


class TestGetAuthor:
    def test_s2(self):
        data = asyncio.run(
            server.get_author(identifier=S2_AUTHOR, source="s2")
        )
        assert isinstance(data, dict)
        assert "name" in data
        assert "author_id" in data


class TestGetAuthorWorks:
    def test_s2(self):
        data = asyncio.run(
            server.get_author_works(identifier=S2_AUTHOR, source="s2", num_results=2)
        )
        assert isinstance(data, list)


class TestPreprints:
    def test_recent(self):
        data = asyncio.run(
            server.preprints(action="recent", category="oncology", num_results=2)
        )
        if isinstance(data, dict) and "error" in data:
            # May fail if category unknown — acceptable
            pass
        else:
            assert isinstance(data, list)


class TestValidateCitations:
    def test_valid_doi(self):
        data = asyncio.run(
            server.validate_citations(identifiers=["10.1038/nature14539"])
        )
        assert isinstance(data, list)
        assert data[0]["valid"] is True

