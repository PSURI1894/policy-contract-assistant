# Corpus sources & licensing

The assistant indexes the four PDFs in this directory. They are committed to the repo so
the vector index is reproducible in CI and Docker **without fetching anything at build
time**. All four are freely redistributable; provenance and license for each are below.

Regenerate the whole corpus with:

```bash
uv run --with fpdf2 python scripts/build_corpus.py
```

| File | Document | Source | License |
|---|---|---|---|
| `gdpr.pdf` | Regulation (EU) 2016/679 — General Data Protection Regulation (consolidated text) | [EUR-Lex, CELEX 32016R0679](https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32016R0679) | EU legislation — freely reproducible ([EUR-Lex reuse notice](https://eur-lex.europa.eu/content/legal-notice/legal-notice.html)) |
| `common_paper_mutual_nda.pdf` | Common Paper Mutual Non-Disclosure Agreement (Standard Terms v1.0) | [github.com/CommonPaper/Mutual-NDA](https://github.com/CommonPaper/Mutual-NDA) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) © Common Paper |
| `common_paper_cloud_service_agreement.pdf` | Common Paper Cloud Service Agreement (Standard Terms) | [github.com/CommonPaper/CSA](https://github.com/CommonPaper/CSA) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) © Common Paper |
| `common_paper_data_processing_agreement.pdf` | Common Paper Data Processing Agreement (Standard Terms) | [github.com/CommonPaper/DPA](https://github.com/CommonPaper/DPA) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) © Common Paper |

## Notes

- **GDPR** is downloaded verbatim from EUR-Lex (digital text, ~88 pages). Some kerning
  artifacts from the source PDF survive extraction (e.g. occasional intra-word spaces);
  this is representative of real-world PDF ingestion.
- The **Common Paper** agreements are published as markdown. `scripts/build_corpus.py`
  renders them to PDF, **preserving each clause's real section number** (encoded in the
  source as `<span ... id="4.2">`) so the assistant can cite clauses precisely
  (e.g. "Cloud Service Agreement, p.3, §4.2"). The substance of the text is unmodified.
- Why this mix: a **regulation** (GDPR) plus three **commercial agreements** (an NDA, a
  SaaS subscription contract, and a data-processing agreement) gives realistic legal/
  compliance coverage — including documents that cross-reference each other (the CSA's
  privacy clause points to a DPA; the DPA implements GDPR obligations), which exercises
  cross-document retrieval.
