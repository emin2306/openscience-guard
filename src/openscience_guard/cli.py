"""Command-line interface for JSON reference manifests."""
import argparse
import json
import os
from pathlib import Path
import sys
from .core import Client, audit


def main(argv=None):
    parser = argparse.ArgumentParser(description="Audit scientific reference identifiers and metadata")
    parser.add_argument("input", type=Path, help="JSON array of reference objects")
    parser.add_argument("--output", type=Path, help="Write JSON report to this file instead of stdout")
    parser.add_argument("--email", default=os.environ.get("OSG_EMAIL"), help="Contact email for metadata API requests (required for PMID checks)")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on alerts or unresolved references")
    args = parser.parse_args(argv)
    try:
        if args.email and ("@" not in args.email or any(c.isspace() for c in args.email)):
            raise ValueError("Provide a valid contact email without whitespace")
        if args.input.stat().st_size > 2_000_000:
            raise ValueError("Input exceeds 2 MB")
        references = json.loads(args.input.read_text(encoding="utf-8"))
        report = audit(references, Client(args.email))
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            if args.input.resolve() == args.output.resolve():
                raise ValueError("Output must not overwrite input")
            args.output.write_text(payload, encoding="utf-8")
        else:
            print(payload, end="")
        if args.strict and (report["summary"]["with_alerts"] or report["summary"]["found"] != report["summary"]["total"]):
            return 1
        return 0
    except (OSError, ValueError) as exc:
        print(f"openscience-guard: {exc}", file=sys.stderr)
        return 2
