#!/usr/bin/env python3
"""
Meeting Bot CLI

Usage:
  python main.py --platform meet --url https://meet.google.com/xxx-xxxx-xxx
  python main.py --platform zoom --meeting-id 123456789 --password secret
"""

import argparse
import logging
import sys

from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="meeting-bot",
        description="Automated meeting recorder, transcriber, and summarizer.",
    )
    parser.add_argument(
        "--platform",
        required=True,
        choices=["meet", "zoom"],
        help="Meeting platform: 'meet' for Google Meet, 'zoom' for Zoom",
    )
    parser.add_argument(
        "--url",
        default=None,
        help="Full meeting URL (required for Google Meet; optional for Zoom)",
    )
    parser.add_argument(
        "--meeting-id",
        dest="meeting_id",
        default=None,
        help="Zoom meeting ID (numeric)",
    )
    parser.add_argument(
        "--password",
        default=None,
        help="Meeting password (Zoom)",
    )
    parser.add_argument(
        "--name",
        default="Meeting Bot",
        help="Display name shown in the meeting (default: 'Meeting Bot')",
    )
    parser.add_argument(
        "--output-dir",
        dest="output_dir",
        default=None,
        help="Override default output directory (default: ./outputs)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Whisper model to use (default: large-v3 or WHISPER_MODEL env var)",
    )
    parser.add_argument(
        "--summary-lang",
        dest="summary_lang",
        default="en",
        choices=["en", "bn", "auto"],
        help="Language for summary output (default: en)",
    )
    parser.add_argument(
        "--no-summary",
        dest="no_summary",
        action="store_true",
        help="Skip summarization step, output transcript only",
    )
    parser.add_argument(
        "--chunk-size",
        dest="chunk_size",
        type=int,
        default=10,
        help="Audio recording chunk size in minutes (default: 10)",
    )
    parser.add_argument(
        "--noise-reduction",
        dest="noise_reduction",
        action="store_true",
        help="Apply noise reduction during audio processing (slower)",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    import pipeline

    try:
        result = pipeline.run(
            platform=args.platform,
            url=args.url,
            meeting_id=args.meeting_id,
            password=args.password,
            display_name=args.name,
            output_dir=args.output_dir,
            whisper_model=args.model,
            summary_lang=args.summary_lang,
            no_summary=args.no_summary,
            chunk_size=args.chunk_size,
            use_noise_reduction=args.noise_reduction,
        )
        print(f"Transcript (JSON): {result['transcript_json']}")
        print(f"Transcript (TXT):  {result['transcript_txt']}")
        if result["summary"]:
            print(f"Summary:           {result['summary']}")
        return 0
    except (ValueError, EnvironmentError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted by user.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
