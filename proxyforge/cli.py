"""Argumen CLI tanpa dialog GUI; gunakan tanpa argumen untuk menu interaktif."""

import argparse
import asyncio
from collections.abc import Sequence
from dataclasses import replace
from math import isfinite
from pathlib import Path

import httpx
from rich.console import Console
from rich.table import Table
from rich.text import Text

from proxyforge import __version__
from proxyforge.checker.live_checker import LiveChecker
from proxyforge.config import Config
from proxyforge.core.models import Protocol, Proxy, Status
from proxyforge.core.results import filter_and_sort_results, unique_endpoints
from proxyforge.core.scraping import scrape_sources
from proxyforge.io.exports import export_proxies
from proxyforge.io.readers import read_proxy_file
from proxyforge.scrapers.registry import SCRAPERS, get_scrapers
from proxyforge.ui.menu import OperationProgress, protocol_label, show_protocol_summary, show_source_summary


def _nonnegative_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Must be a non-negative number.") from exc
    if not isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("Must be a finite non-negative number.")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="proxyforge", description="Scrape and check public proxies without a GUI.",
        epilog="Run without arguments to open the interactive menu.",
    )
    parser.add_argument("--version", action="version", version=f"proxyforge {__version__}")
    parser.add_argument("--config", type=Path, help="Read settings from this JSON file.")
    commands = parser.add_subparsers(dest="command", required=True)
    scrape = commands.add_parser("scrape", help="Collect proxies from active sources.")
    check = commands.add_parser("check", help="Check proxies from a file without a dialog.")
    sources = commands.add_parser("sources", help="List available source IDs.")
    for command in [scrape, check, sources]:
        # SUPPRESS mempertahankan nilai --config yang diletakkan sebelum subcommand.
        command.add_argument("--config", type=Path, default=argparse.SUPPRESS,
                             help="Read settings from this JSON file.")
    for command in [scrape, check]:
        command.add_argument("--workers", type=int, help="Concurrent workers (1-1000).")
        command.add_argument("--timeout", type=float, help="Timeout in seconds (greater than 0, up to 300).")
        command.add_argument("--format", choices=["txt", "urls", "json", "csv"], default="txt",
                             help="Output format (default: grouped txt).")
        command.add_argument("--output", type=Path, help="Destination file; defaults to proxy/live with the format extension.")
    scrape.add_argument("--sources", help="Comma-separated source IDs; overrides the active list for this run.")
    check.add_argument("input", type=Path, help="UTF-8 proxy list to check.")
    check.add_argument("--protocol", choices=["auto", *[p.value for p in Protocol]], default="auto",
                       help="auto preserves known input protocols; an explicit value overrides every candidate.")
    check.add_argument("--test-url", help="HTTP/HTTPS endpoint used to check proxies.")
    check.add_argument("--validation", choices=["status", "ip"],
                       help="status checks 2xx headers; ip also validates a bounded IP response body.")
    check.add_argument("--all-results", action="store_true",
                       help="Include DEAD results in JSON/CSV; otherwise export LIVE results only.")
    check.add_argument("--cache-ttl", type=int,
                       help="Override the result cache lifetime in seconds; 0 disables it.")
    check.add_argument("--protocol-filter", choices=[p.value for p in Protocol],
                       help="Export only results using this detected protocol.")
    check.add_argument("--status", choices=[Status.LIVE.value, Status.DEAD.value],
                       help="Export only LIVE or DEAD results.")
    check.add_argument("--min-response-ms", type=_nonnegative_float,
                       help="Keep results at or above this response time in milliseconds.")
    check.add_argument("--max-response-ms", type=_nonnegative_float,
                       help="Keep results at or below this response time in milliseconds.")
    check.add_argument("--sort-by", choices=["response-time", "protocol", "ip", "status"],
                       help="Sort exported results; unknown latency/protocol values stay last.")
    check.add_argument("--descending", action="store_true",
                       help="Sort in descending order when --sort-by is set.")
    return parser


def _config(args: argparse.Namespace) -> Config:
    if args.config is not None and not args.config.is_file():
        raise FileNotFoundError(f"Configuration file does not exist: {args.config}")
    config = Config.load(args.config or "config.json")
    changes = {}
    for argument, field in [("workers", "concurrency"), ("timeout", "timeout"),
                            ("test_url", "test_url"), ("validation", "validation_mode"),
                            ("cache_ttl", "cache_ttl_seconds")]:
        value = getattr(args, argument, None)
        if value is not None:
            changes[field] = value
    if getattr(args, "sources", None) is not None:
        selected = [value.strip() for value in args.sources.split(",")]
        if any(not value for value in selected):
            raise ValueError("--sources must contain nonempty comma-separated IDs.")
        changes["active_sources"] = selected
    config = replace(config, **changes)
    if args.command == "scrape":
        unknown = set(config.active_sources) - SCRAPERS.keys()
        if unknown:
            raise ValueError(f"Unknown sources: {', '.join(sorted(unknown))}. Use 'proxyforge sources'.")
    return config


def _destination(args: argparse.Namespace) -> Path:
    if args.output is not None:
        return args.output
    name = "proxy" if args.command == "scrape" else "live"
    extension = args.format if args.format in {"json", "csv"} else "txt"
    return Path(f"{name}.{extension}")


def _same_file(first: Path, second: Path) -> bool:
    if first.resolve() == second.resolve():
        return True
    return first.exists() and second.exists() and first.samefile(second)


def _show_sources(console: Console) -> None:
    table = Table(title="Available proxy sources")
    table.add_column("ID")
    table.add_column("Name")
    for key, scraper in SCRAPERS.items():
        table.add_row(Text(key), Text(scraper.name))
    console.print(table)


async def _scrape(config: Config, args: argparse.Namespace, console: Console) -> int:
    if not config.active_sources:
        console.print(Text("No sources are active. Select sources with --sources.", style="yellow"))
        return 1
    async with httpx.AsyncClient(trust_env=False) as client:
        scrapers = get_scrapers(config, client)
        with OperationProgress(console, len(scrapers), checking=False) as progress:
            results = await scrape_sources(scrapers, workers=config.concurrency,
                                           on_start=progress.source_started,
                                           on_result=progress.source_finished)
    show_source_summary(console, results)
    if all(result.error is not None for result in results):
        console.print(Text("All sources failed. Previous output was preserved.", style="red"))
        return 1
    proxies = unique_endpoints(p for result in results for p in result.proxies)
    path = _destination(args)
    count = export_proxies(proxies, path, format=args.format)
    show_protocol_summary(console, proxies, title="Scraped endpoints by protocol")
    console.print(Text(f"Saved {count} unique endpoints to {path}.", style="green"))
    return 0


def _show_exit_ips(console: Console, proxies: Sequence[Proxy]) -> None:
    observed = [p for p in proxies if p.exit_ip is not None]
    if not observed:
        return
    table = Table(title="Observed exit IPs (first 10 results)")
    table.add_column("Proxy", overflow="fold")
    table.add_column("Protocol")
    table.add_column("Exit IP", overflow="fold")
    for proxy in observed[:10]:
        table.add_row(Text(proxy.endpoint), protocol_label(proxy.protocol), Text(proxy.exit_ip))
    console.print(table)
    console.print(Text("Exit IPs are reported by the test endpoint and do not prove anonymity."))


async def _check(config: Config, args: argparse.Namespace, console: Console) -> int:
    loaded = read_proxy_file(args.input)
    if loaded.duplicate_count:
        console.print(Text(f"Skipped {loaded.duplicate_count} duplicate input records."))
    if loaded.issues:
        console.print(Text(f"Found {len(loaded.issues)} invalid lines/metadata entries.", style="yellow"))
        for issue in loaded.issues[:5]:
            console.print(Text(f"Line {issue.line_number}: {issue.reason}", style="yellow"))
    if not loaded.proxies:
        console.print(Text("No valid proxies found. Previous output was preserved.", style="red"))
        return 1
    proxies = loaded.proxies
    if args.protocol != "auto":
        proxies = unique_endpoints(replace(p, protocol=Protocol(args.protocol),
                                           response_time_ms=None, exit_ip=None, checked_at=None)
                                   for p in proxies)
    console.print(Text(f"Checking {len(proxies)} candidates | validation: {config.validation_mode}"))
    with OperationProgress(console, len(proxies), checking=True) as progress:
        checker = LiveChecker(config, cache_path=Path(".proxyforge-cache.sqlite3"))
        results = await checker.check_many(proxies, on_start=progress.proxy_started,
                                            on_result=progress.proxy_finished)
    all_live = sum(proxy.status is Status.LIVE for proxy in results)
    all_dead = len(results) - all_live
    results = filter_and_sort_results(
        results, protocol=args.protocol_filter, status=args.status,
        min_response_ms=args.min_response_ms, max_response_ms=args.max_response_ms,
        sort_by=args.sort_by, descending=args.descending,
    )
    live = [p for p in results if p.status is Status.LIVE]
    path = _destination(args)
    count = export_proxies(results, path, format=args.format, live_only=not args.all_results)
    console.print(Text(
        f"{all_live} live out of {len(proxies)} checked; "
        f"{all_dead} dead; {len(results)} match filters."
    ))
    cache_hits = getattr(checker, "cache_hits", 0)
    if cache_hits:
        console.print(Text(f"Used {cache_hits} cached check results."))
    show_protocol_summary(console, unique_endpoints(live), title="Live endpoints by protocol")
    _show_exit_ips(console, live)
    console.print(Text(f"Saved {count} unique endpoints to {path}.", style="green"))
    return 0


def run(argv: Sequence[str], console: Console | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    console = console if console is not None else Console()
    if args.command == "sources":
        _show_sources(console)
        return 0
    if args.command == "check" and args.all_results and args.format not in {"json", "csv"}:
        parser.error("--all-results requires --format json or csv.")
    if args.command == "check":
        if (args.min_response_ms is not None and args.max_response_ms is not None
                and args.min_response_ms > args.max_response_ms):
            parser.error("--min-response-ms cannot exceed --max-response-ms.")
        if args.status == Status.DEAD.value and not args.all_results:
            parser.error("--status dead requires --all-results.")
        if args.descending and args.sort_by is None:
            parser.error("--descending requires --sort-by.")
    try:
        destination = _destination(args)
        if args.command == "check" and _same_file(args.input, destination):
            parser.error("Input and output must be different files.")
        if _same_file(args.config or Path("config.json"), destination):
            parser.error("Output must not overwrite the configuration file.")
        config = _config(args)
    except ValueError as exc:
        parser.error(str(exc))
    except OSError as exc:
        console.print(Text(f"Configuration error: {exc}", style="red"))
        return 1
    try:
        action = _scrape if args.command == "scrape" else _check
        return asyncio.run(action(config, args, console))
    except KeyboardInterrupt:
        console.print(Text("Operation cancelled. No incomplete results were exported.", style="yellow"))
        return 130
    except (OSError, ValueError, httpx.HTTPError, ImportError) as exc:
        console.print(Text(f"Operation failed: {exc}", style="red"))
        return 1
