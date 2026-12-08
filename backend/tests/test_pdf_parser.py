"""Unit tests for PydanticAI PDF bulletin parser using TestModel and FunctionModel."""

from datetime import date

import pytest
from pydantic_ai import BinaryContent
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from miriam_backend.models import DAY_ORDER
from miriam_backend.pdf_parser import parse_bulletin_pdf

DUMMY_PDF_BYTES = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


def _sample_formation_payload() -> dict[str, object]:
    return {
        "issue_number": 765,
        "issue_date": "2026-12-09",
        "kind": "formation",
        "intro_title": "Kochani!",
        "pastor_intro": "Zapraszam do codziennej lektury Litania Loretańska.",
        "readings": [
            {
                "day_of_week": day,
                "title": f"Rozważanie {day}",
                "motto_quote": "Bóg jest naszą największą siłą.",
                "scripture_reference": "Ps 18,3",
                "scripture_text": "Pan moją opoką i twierdzą.",
                "body_markdown": f"Pełna treść formacyjna na {day}.",
                "reflection_questions": ["Co dziś najbardziej mnie porusza?"],
            }
            for day in DAY_ORDER
        ],
        "announcements": [
            {
                "order": 1,
                "title": "Wieczór Charyzmatyczny",
                "body_markdown": "Zapraszamy w środę 9 grudnia o godz. 18:00.",
                "links": ["https://miriam.rzeszow.pl/kalendarz/"],
            }
        ],
    }


async def test_parse_formation_bulletin_with_test_model() -> None:
    model = TestModel(custom_output_args=_sample_formation_payload())

    result = await parse_bulletin_pdf(
        DUMMY_PDF_BYTES,
        pdf_url="https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf",
        model=model,
    )

    bulletin = result.bulletin
    assert bulletin.issue_number == 765
    assert bulletin.issue_date == date(2026, 12, 9)
    assert bulletin.kind == "formation"
    assert len(bulletin.readings) == 6
    assert bulletin.readings[0].day_of_week == "czwartek"
    assert bulletin.readings[0].reading_date == date(2026, 12, 10)
    assert bulletin.readings[-1].day_of_week == "wtorek"
    assert bulletin.readings[-1].reading_date == date(2026, 12, 15)
    assert bulletin.validation_warnings == []
    assert len(bulletin.announcements) == 1
    assert result.input_tokens is not None


async def test_parse_announcements_only_bulletin_with_test_model() -> None:
    model = TestModel(
        custom_output_args={
            "issue_number": 759,
            "issue_date": "2026-10-28",
            "kind": "announcements_only",
            "intro_title": None,
            "pastor_intro": None,
            "readings": [],
            "announcements": [
                {
                    "order": 1,
                    "title": "Spotkanie modlitewne",
                    "body_markdown": "Najbliższe spotkanie w środę w DD Tabor.",
                    "links": [],
                }
            ],
        }
    )

    result = await parse_bulletin_pdf(
        DUMMY_PDF_BYTES,
        pdf_url="https://miriam.rzeszow.pl/wp-content/uploads/2026/10/759.pdf",
        model=model,
    )

    assert result.bulletin.kind == "announcements_only"
    assert result.bulletin.readings == []
    assert len(result.bulletin.announcements) == 1
    assert result.bulletin.validation_warnings == []


async def test_parse_bulletin_sends_pdf_binary_content() -> None:
    seen_binary_parts: list[BinaryContent] = []

    def fake_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        for message in messages:
            for part in message.parts:
                content = getattr(part, "content", None)
                if isinstance(content, list):
                    for item in content:
                        if isinstance(item, BinaryContent):
                            seen_binary_parts.append(item)

        tool_name = info.output_tools[0].name
        return ModelResponse(
            parts=[ToolCallPart(tool_name=tool_name, args=_sample_formation_payload())]
        )

    result = await parse_bulletin_pdf(
        DUMMY_PDF_BYTES,
        pdf_url="https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf",
        model=FunctionModel(fake_model),
    )

    assert result.bulletin.issue_number == 765
    assert len(seen_binary_parts) == 1
    assert seen_binary_parts[0].media_type == "application/pdf"
    assert seen_binary_parts[0].data == DUMMY_PDF_BYTES


async def test_parse_bulletin_rejects_non_pdf_bytes() -> None:
    with pytest.raises(ValueError, match="valid PDF"):
        await parse_bulletin_pdf(
            b"<html>not a pdf</html>",
            pdf_url="https://miriam.rzeszow.pl/bad.pdf",
            model=TestModel(),
        )
