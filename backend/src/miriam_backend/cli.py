"""Manual CLI tool for inspecting live data and generating Web Push VAPID keys."""

import argparse
import asyncio
import base64
import json
from datetime import date

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from miriam_backend.config import get_settings
from miriam_backend.fetcher import MiriamFetcher
from miriam_backend.pdf_parser import parse_bulletin_pdf


def generate_vapid_keys() -> tuple[str, str]:
    """Generate a URL-safe base64 VAPID `(public_key, private_key)` pair for Web Push."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    private_raw = private_key.private_numbers().private_value.to_bytes(32, "big")
    public_raw = private_key.public_key().public_bytes(
        Encoding.X962,
        PublicFormat.UncompressedPoint,
    )
    public_b64 = base64.urlsafe_b64encode(public_raw).rstrip(b"=").decode("ascii")
    private_b64 = base64.urlsafe_b64encode(private_raw).rstrip(b"=").decode("ascii")
    return public_b64, private_b64


async def _cmd_calendar() -> None:
    settings = get_settings()
    fetcher = MiriamFetcher(
        base_url=settings.miriam_base_url,
        timeout_seconds=settings.http_timeout_seconds,
    )
    events = await fetcher.fetch_calendar_events()
    payload = [event.model_dump(mode="json") for event in events]
    print(json.dumps(payload, ensure_ascii=False, indent=2))


async def _cmd_list(year: int, limit: int) -> None:
    settings = get_settings()
    fetcher = MiriamFetcher(
        base_url=settings.miriam_base_url,
        timeout_seconds=settings.http_timeout_seconds,
    )
    links = await fetcher.fetch_bulletin_links(year)
    payload = [link.model_dump(mode="json") for link in links[:limit]]
    print(json.dumps(payload, ensure_ascii=False, indent=2))


async def _cmd_parse(pdf_url: str) -> None:
    settings = get_settings()
    fetcher = MiriamFetcher(
        base_url=settings.miriam_base_url,
        timeout_seconds=settings.http_timeout_seconds,
    )
    pdf_bytes = await fetcher.download_pdf(pdf_url)
    result = await parse_bulletin_pdf(pdf_bytes, pdf_url=pdf_url, settings=settings)
    output = {
        "tokens": {
            "input": result.input_tokens,
            "output": result.output_tokens,
        },
        "bulletin": result.bulletin.model_dump(mode="json"),
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


def _cmd_generate_vapid() -> None:
    public_key, private_key = generate_vapid_keys()
    print(f"VAPID_PUBLIC_KEY={public_key}")
    print(f"VAPID_PRIVATE_KEY={private_key}")


def main() -> None:
    """Entrypoint for the `miriam-poc` CLI."""
    parser = argparse.ArgumentParser(description="Miriam Companion CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("calendar", help="Fetch and parse /kalendarz/ events")

    list_parser = subparsers.add_parser("list", help="List bulletin PDFs for a year")
    list_parser.add_argument("--year", type=int, default=date.today().year)
    list_parser.add_argument("--limit", type=int, default=10)

    parse_parser = subparsers.add_parser(
        "parse",
        help="Download and parse a single bulletin PDF using configured Gemini model",
    )
    parse_parser.add_argument("--url", required=True, help="Full PDF URL to parse")

    subparsers.add_parser(
        "generate-vapid",
        help="Generate a fresh VAPID key pair for Web Push (SwPush + pywebpush)",
    )

    args = parser.parse_args()
    if args.command == "calendar":
        asyncio.run(_cmd_calendar())
    elif args.command == "list":
        asyncio.run(_cmd_list(args.year, args.limit))
    elif args.command == "parse":
        asyncio.run(_cmd_parse(args.url))
    elif args.command == "generate-vapid":
        _cmd_generate_vapid()


if __name__ == "__main__":
    main()
