"""Unified CLI entrypoint for HookVault (`python3 -m hookvault <command>`)."""

import argparse

from . import classifier, db, query, scraper, server, transcriber


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hookvault",
        description="HookVault — Local Ad Creative Intelligence Studio powered by Whisper & TypeSafe Jev 1.14",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    server.add_parser(sub)
    scraper.add_parser(sub)
    transcriber.add_parser(sub)
    classifier.add_parser(sub)
    db.add_parser(sub)
    query.add_parser(sub)
    return parser


def main(argv: list[str] | None = None):
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
