"""casefile-validate <package>: exit 0 when the package conforms, 1 when not."""
import argparse
import json
import sys

from .validator import validate


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="casefile-validate")
    parser.add_argument("package", help="a package (.zip) or a folder with its files")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--allow-unsealed", action="store_true",
                        help="accept a package whose manifest the holder did not seal")
    parser.add_argument("--lang", choices=["es", "en"], default="es", help="language of the messages")
    args = parser.parse_args(argv)
    verdict = validate(args.package, require_seal=not args.allow_unsealed, lang=args.lang)
    if args.json:
        print(json.dumps({
            "ok": verdict.ok, "expediente": verdict.case_file,
            "problemas": [f.__dict__ for f in verdict.findings],
        }, ensure_ascii=False, indent=2))
    else:
        print(verdict.summary)
        for finding in verdict.findings:
            print(f"  [{finding.rule}] {finding.message}")
    return 0 if verdict.ok else 1


if __name__ == "__main__":
    sys.exit(main())
