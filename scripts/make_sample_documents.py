"""Generate realistic sample PDFs used for demos and evaluation.

Run from the repository root:
    .venv/Scripts/python scripts/make_sample_documents.py
"""

from __future__ import annotations

from pathlib import Path

import fitz

OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "sample_documents"

DOCUMENTS = {
    "Q3_Financial_Report.pdf": [
        (
            "Northwind Analytics — Q3 FY2026 Financial Report",
            [
                "Northwind Analytics Inc. reported total revenue of $4.82 million for the third quarter of "
                "fiscal year 2026, an increase of 18 percent compared with $4.08 million in Q2.",
                "Subscription revenue contributed $3.55 million, while professional services contributed "
                "$1.27 million. Gross margin improved from 71 percent to 74 percent.",
                "Operating expenses were $3.10 million, of which research and development accounted for "
                "$1.24 million and sales and marketing for $0.98 million.",
                "Net income reached $0.61 million, compared with a net loss of $0.12 million in the previous "
                "quarter. Cash and cash equivalents stood at $7.4 million on 30 September 2026.",
            ],
        ),
        (
            "Customer and Operational Metrics",
            [
                "The company ended the quarter with 1,240 active customers, up from 1,095 at the end of Q2. "
                "Net revenue retention was 116 percent.",
                "Average annual contract value increased to $15,600. Enterprise customers now represent "
                "42 percent of total revenue, compared with 35 percent a year earlier.",
                "Customer churn declined to 1.8 percent annually. Support response time averaged 2.4 hours "
                "for enterprise accounts and 6.1 hours for self-serve accounts.",
                "The company hired 24 employees during the quarter, bringing total headcount to 186. "
                "Engineering remains the largest function with 78 employees.",
            ],
        ),
        (
            "Outlook and Risks",
            [
                "Management expects Q4 revenue between $5.2 million and $5.4 million, representing growth of "
                "approximately 20 percent year over year.",
                "The primary risks identified are lengthening enterprise sales cycles, foreign exchange "
                "volatility in European markets, and dependence on two cloud infrastructure providers.",
                "The board approved a research and development budget of $1.4 million for Q4, focused on the "
                "document intelligence roadmap and a new retrieval evaluation programme.",
            ],
        ),
    ],
    "Vendor_Agreement.pdf": [
        (
            "Master Services Agreement",
            [
                "This Master Services Agreement is entered into between Northwind Analytics Inc. and "
                "Brightline Data Services LLC, effective 1 March 2026.",
                "Brightline Data Services LLC shall provide document processing, OCR and data enrichment "
                "services to Northwind Analytics Inc. for a period of 24 months.",
                "The total contract value is $480,000, payable in quarterly instalments of $60,000. "
                "Invoices are due within 30 days of receipt.",
                "Either party may terminate this agreement for convenience with 90 days written notice. "
                "Termination for material breach requires 30 days to cure after written notice.",
            ],
        ),
        (
            "Confidentiality and Data Protection",
            [
                "Each party shall keep confidential all non-public information received from the other party "
                "and shall use it only for the purposes of this agreement.",
                "Brightline shall process personal data only on documented instructions from Northwind and "
                "shall notify Northwind within 72 hours of becoming aware of a personal data breach.",
                "Confidentiality obligations survive termination for a period of five years, except for trade "
                "secrets, which remain protected indefinitely.",
            ],
        ),
        (
            "Liability and Service Levels",
            [
                "Brightline's aggregate liability under this agreement is capped at the fees paid in the "
                "twelve months preceding the claim, excluding breaches of confidentiality and data protection.",
                "The service level objective is 99.9 percent monthly availability. If availability falls "
                "below 99.5 percent, Northwind is entitled to a service credit of 10 percent of the monthly fee.",
                "Brightline must maintain SOC 2 Type II certification and provide an annual audit report.",
                "This agreement is governed by the laws of the State of Delaware.",
            ],
        ),
    ],
    "Product_Roadmap.pdf": [
        (
            "DocMind Product Roadmap 2026",
            [
                "The 2026 roadmap focuses on three themes: retrieval quality, collaborative knowledge bases, "
                "and enterprise governance.",
                "In Q1 2026 the team shipped hybrid search with reciprocal rank fusion and a citation viewer, "
                "reducing unsupported answers by 38 percent in internal evaluation.",
                "Q2 2026 delivered workspace-level permissions, audit logging, and the AI Studio summariser. "
                "Adoption reached 61 percent of active workspaces by the end of the quarter.",
            ],
        ),
        (
            "Planned Deliverables",
            [
                "Q3 2026 will introduce cross-document comparison with evidence tables and a rebuilt document "
                "viewer with passage highlighting.",
                "Q4 2026 plans include on-premise deployment packaging, a public API, and support for "
                "structured extraction templates.",
                "The team will evaluate Llama 3.3 70B through Groq as the default hosted model while keeping "
                "OpenAI and Ollama adapters available.",
                "Success metrics for Q4 are: median answer latency below 3 seconds, citation click-through "
                "above 40 percent, and positive feedback above 85 percent.",
            ],
        ),
        (
            "Resourcing and Risks",
            [
                "The roadmap assumes a team of six engineers and one designer. A dedicated security engineer "
                "is planned for Q4.",
                "Key risks include embedding model migration costs, vector database operating expenses, and "
                "dependency on third-party inference providers.",
            ],
        ),
    ],
}


def render_document(filename: str, pages: list[tuple[str, list[str]]]) -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    target = OUTPUT / filename
    document = fitz.open()
    for index, (title, paragraphs) in enumerate(pages):
        page = document.new_page()
        y = 72
        page.insert_text((72, y), title, fontsize=16, fontname="helv")
        y += 36
        for paragraph in paragraphs:
            rect = fitz.Rect(72, y, 523, y + 120)
            page.insert_textbox(rect, paragraph, fontsize=11, fontname="helv", align=0)
            y += 96
        page.insert_text((72, 780), f"Page {index + 1} of {len(pages)}", fontsize=8, fontname="helv")
    document.save(target)
    document.close()
    return target


def main() -> None:
    for filename, pages in DOCUMENTS.items():
        path = render_document(filename, pages)
        print(f"created {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
