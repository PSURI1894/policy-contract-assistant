"""Ingestion logic — title prettifying, section detection, and chunking. All offline."""

from langchain_core.documents import Document

from policy_assistant.ingest import chunk_documents, detect_section, prettify_title


def test_prettify_title_handles_acronyms_and_separators():
    assert prettify_title("common_paper_mutual_nda") == "Common Paper Mutual NDA"
    assert prettify_title("gdpr") == "GDPR"
    assert prettify_title("common_paper_cloud_service_agreement") == "Common Paper Cloud Service Agreement"


def test_detect_section_finds_clause_numbers_and_articles():
    assert detect_section("4.2 Invoicing. For a Payment Process with invoicing ...") == "4.2"
    assert detect_section("... must notify the authority under Article 33 of this Regulation") == "Article 33"
    assert detect_section("Section 8.4 governs the liability cap and its exceptions") == "Section 8.4"


def test_detect_section_returns_none_for_plain_text_and_dates():
    assert detect_section("This paragraph has no clause headings at all.") is None
    # The GDPR's "4.5.2016" publication date must not be mistaken for a clause number.
    assert detect_section("4.5.2016 EN Official Journal of the European Union") is None


def test_chunking_preserves_page_metadata_and_tags_sections():
    doc = Document(
        page_content=("8.1 Liability. Each party's liability is capped. " * 60),
        metadata={"title": "Test Contract", "source": "test_contract.pdf", "page": 3},
    )
    chunks = chunk_documents([doc], chunk_size=500, chunk_overlap=50)
    assert len(chunks) > 3
    assert all(len(c.page_content) <= 500 for c in chunks)
    assert all(c.metadata["page"] == 3 for c in chunks)
    assert all(c.metadata["source"] == "test_contract.pdf" for c in chunks)
    assert all("start_index" in c.metadata for c in chunks)
    # The clause heading "8.1" should be detected on at least one chunk.
    assert any(c.metadata.get("section") == "8.1" for c in chunks)
