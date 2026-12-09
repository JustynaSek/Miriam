"""PydanticAI-based multimodal PDF parser for Miriam community bulletins."""

import os
from dataclasses import dataclass

from pydantic_ai import Agent, BinaryContent
from pydantic_ai.models import Model

from miriam_backend.config import Settings, get_settings
from miriam_backend.models import Bulletin, BulletinExtraction

SYSTEM_PROMPT = """
You are a precise document extractor for Polish Catholic community bulletins
("Biuletyn Wspólnoty Miriam" from Rzeszów).

Your task is to convert a two-column A4 printable PDF bulletin into structured JSON
strictly following the output schema.

Rules:
1. SEPARATE sidebar/footer metadata from main formation content:
   - Do NOT mix the left sidebar ("Struktura Wspólnoty", "Animatorzy diakonii",
     meeting venue note, community phone) or the repeating "Regulamin korzystania z
     Pogotowia Modlitewnego" into `readings` or `announcements`.
   - Instead, extract them cleanly into the dedicated `community_info` object!
2. Header metadata (page 1):
   - Extract `issue_number` (integer, e.g. from "NUMER 765").
   - Extract `issue_date` strictly from the date printed at the top of page 1
     (convert Polish date like "09 grudzień 2026" or "7 stycznia 2026" to ISO YYYY-MM-DD).
3. Bulletin kind:
   - If the PDF contains NO daily formation entries (only announcements), set
     `kind = "announcements_only"` and `readings = []`.
   - Otherwise set `kind = "formation"` and extract every daily formation entry.
4. Daily formation entries (`readings`):
   - Map Polish day names to ASCII lowercase keys:
     Czwartek -> "czwartek", Piątek -> "piatek", Sobota -> "sobota",
     Niedziela -> "niedziela", Poniedziałek -> "poniedzialek", Wtorek -> "wtorek".
   - Preserve the original Polish wording faithfully — DO NOT summarize, shorten,
     or paraphrase reflections or prayers.
   - Fix only obvious PDF layout artifacts (e.g. broken line wraps inside words/URLs,
     missing space after list numbers like "2.Posługa" -> "2. Posługa").
   - Handle both prose style (continuous paragraphs with an inline Bible quote) and
     subsection style ("Modlitwa:", "Fragment Biblii:", "Nauczanie Kościoła:",
     "Przykład z życia świętego:", "Opis:", "Pytania do refleksji:").
   - Put the main Bible quote in `scripture_text` and its citation (e.g. "Ps 18,3",
     "Mt 7,24") in `scripture_reference` when present.
   - Put numbered reflection questions ("Pytania do refleksji") in `reflection_questions`.
   - Format the full daily reflection cleanly in `body_markdown` (keep subsection
     headings as `### Heading` if the PDF uses subsections).
5. Announcements (`announcements`):
   - Extract each numbered item from the "Ogłoszenia" section (order = 1, 2, ...),
     excluding the repeating "Regulamin korzystania z Pogotowia Modlitewnego".
   - Give each announcement a concise Polish `title`, clean `body_markdown`, and
     reconstruct any line-wrapped URLs into `links`.
6. Community contacts (`community_info`):
   - Extract `meeting_place`, `prayer_emergency_sms_number` (community/Pogotowie
     Modlitewne SMS phone number, normalized like "884-315-151"),
     `prayer_emergency_rules` (points a-h from the Regulamin),
     `community_email`, `website_url`, `facebook_url`, `editor_name`,
     `leaders` (from "Struktura Wspólnoty": role, name, optional phone/email),
     and `ministries` (from "Animatorzy diakonii": ministry name and animator name).
""".strip()

USER_PROMPT = (
    "Extract the full structured content of this Miriam community bulletin PDF. "
    "Follow all formatting and fidelity rules."
)


@dataclass(frozen=True, slots=True)
class BulletinParseResult:
    """Parsed bulletin along with LLM token usage metrics."""

    bulletin: Bulletin
    input_tokens: int | None
    output_tokens: int | None


def build_bulletin_agent(model: Model | str) -> Agent[None, BulletinExtraction]:
    """Create a PydanticAI agent configured for structured bulletin extraction."""
    return Agent(
        model=model,
        output_type=BulletinExtraction,
        system_prompt=SYSTEM_PROMPT,
        retries=2,
    )


async def parse_bulletin_pdf(
    pdf_bytes: bytes,
    *,
    pdf_url: str,
    model: Model | str | None = None,
    settings: Settings | None = None,
) -> BulletinParseResult:
    """Parse raw PDF bytes into a validated, date-enriched `Bulletin`."""
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("Input bytes do not appear to be a valid PDF document.")

    resolved_settings = settings or get_settings()
    resolved_model: Model | str = model if model is not None else resolved_settings.model_fast

    if isinstance(resolved_model, str) and resolved_settings.gemini_api_key:
        os.environ.setdefault("GEMINI_API_KEY", resolved_settings.gemini_api_key)

    agent = build_bulletin_agent(resolved_model)
    pdf_content = BinaryContent(data=pdf_bytes, media_type="application/pdf")

    run_result = await agent.run([USER_PROMPT, pdf_content])
    usage = run_result.usage
    bulletin = Bulletin.from_extraction(run_result.output, pdf_url=pdf_url)

    return BulletinParseResult(
        bulletin=bulletin,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
    )
