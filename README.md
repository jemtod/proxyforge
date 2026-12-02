# proxyforge

A Python CLI for collecting free public proxies and checking which ones respond.
Supports HTTP, HTTPS, SOCKS4, and SOCKS5, with numbered menus, a file picker,
headless commands, concurrent checks, and TXT, URL, JSON, or CSV output.
Run it directly with `python main.py`; no packaging step is required.

![proxyforge main menu](docs/screenshots/menu.svg)

The documentation images are recordings of Rich components rendered with
**synthetic data**, not claims about public proxy counts, speed, or availability.
Text versions are available in the [terminal examples folder](docs/screenshots/).
The interactive interface and recorded examples currently use Indonesian.

## Installation

Requires Python 3.11 or later, internet access for scraping and checking, and
Tkinter with an active desktop session for the file dialog in menu 2.

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

Windows PowerShell:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

If `python` is unavailable, use `python3` before activating the virtual
environment. On Debian/Ubuntu, Tkinter is usually provided by
`sudo apt install python3-tk`. On macOS/Windows, use a Python distribution that
includes Tcl/Tk. Headless commands and the other menus remain available if
Tkinter is missing.

HTTPX uses the `httpx[socks]` extra for SOCKS5. SOCKS4 support uses the
`httpx-socks[asyncio]` transport. Both are included in `requirements.txt`:

```bash
python -m pip install 'httpx[socks]' 'httpx-socks[asyncio]'
```

See the [HTTPX documentation](https://www.python-httpx.org/advanced/proxies/)
and [httpx-socks](https://github.com/romis2012/httpx-socks) for transport details.

### The `proxyforge` command

From the project folder, with the virtual environment active:

```bash
./bin/proxyforge
# Or add the local launcher to PATH for the current shell session:
export PATH="$PWD/bin:$PATH"
proxyforge
```

Cross-platform alternative: `python -m proxyforge`. The launcher does not install
a global package. Output files and `config.json` use the **current working
directory**, so run commands from the project folder for consistent file locations.

## Headless commands

Running `python main.py` without a subcommand still opens the interactive menu.
Use the commands below on a VPS, over SSH, or in a scheduled job without opening
a file dialog. The same arguments work with `proxyforge` or
`python -m proxyforge`.

```bash
# Show command help and the installed version:
python main.py --help
python main.py --version

# List registered sources and their configuration IDs:
python main.py sources

# Scrape sources enabled in the current configuration:
python main.py scrape --output proxy.txt

# Select sources and export protocol://ip:port lines:
python main.py scrape --sources source_a,proxifly --format urls --output proxies.urls

# Check an input file without using Tkinter:
python main.py check proxy.txt --workers 50 --timeout 8

# Validate the test response and export live results with metadata:
python main.py check proxy.txt --validation ip --format json --output live.json

# Export every checked candidate, including DEAD results:
python main.py check proxy.txt --format csv --all-results --output results.csv

# Filter and sort checked results before export:
python main.py check proxy.txt --all-results --protocol-filter socks5 --status live \
  --min-response-ms 100 --sort-by response-time --output selected.csv --format csv

# Use a separate configuration for this invocation:
python main.py --config config-ci.json check proxy.txt --output live.txt
```

`scrape` accepts `--sources`, `--workers`, `--timeout`, `--format`, and `--output`.
Source IDs passed to `--sources` form a comma-separated list; otherwise, the
configured active sources are used. `check INPUT` accepts `--protocol`,
`--workers`, `--timeout`, `--test-url`, `--validation`, `--format`, `--output`,
`--all-results`, `--cache-ttl`, protocol/status filters, response-time limits,
and sorting. Use `scrape --help` or `check --help` for command details.

The default `--protocol auto` keeps an input's explicit protocol or section
header and detects the protocol only for unknown entries. Selecting `http`,
`https`, `socks4`, or `socks5` overrides the protocol on **every input candidate**;
it forces a connection method rather than filtering the list.

CLI options apply to the current run and do not save changes to `config.json`.
Use `--config PATH` before or after the subcommand to load another configuration.
Without an explicit `--output`, the filename follows the selected format:

| Format | Scrape output | Check output |
| --- | --- | --- |
| `txt` or `urls` | `proxy.txt` | `live.txt` |
| `json` | `proxy.json` | `live.json` |
| `csv` | `proxy.csv` | `live.csv` |

An explicit `--output` can use any filename; `--format` determines its contents
independently of the filename extension. Input and output paths must resolve to
different files, protecting the input list from being overwritten.
Checks export live endpoints by default. `--all-results` is available only for
JSON and CSV so that failure status and unknown protocols can be represented.
Check filters run after network checks and before export. `--status dead`
requires `--all-results`; response-time limits omit results without a measured
time. Sort choices are `response-time`, `protocol`, `ip`, and `status`, with
`--descending` reversing known values while missing latency/protocol values stay
last.
An explicitly selected configuration file must exist. `sources` lists registered
IDs without loading configuration, so it also works when the configuration file
is missing or malformed.

Headless exit codes:

| Code | Meaning |
| --- | --- |
| 0 | The operation completed, including a completed check with zero live proxies. |
| 1 | An operational error, an explicitly selected configuration file that is missing, input without valid proxies, or no usable sources. |
| 2 | Invalid arguments, malformed configuration or invalid values, or input/output paths that resolve to the same file. |
| 130 | The operation was canceled. |

## Menus

| Number | Action |
| --- | --- |
| 1 | Scrape all active sources, deduplicate endpoints, and save `proxy.txt`. |
| 2 | Open the native file dialog immediately, read the selected file, check proxies, and save live results to `live.txt`. |
| 3 | Read the latest `live.txt` statistics: counts by protocol, available fastest/average response times, and the file timestamp. |
| 4 | Change timeout, concurrent workers, test URL, active sources, and checker cache TTL. Valid changes are saved immediately to `config.json`. |
| 5 | Exit with a closing panel. |

Navigate with numbers and Enter. Select 0 to return from a settings submenu.
Ctrl+C during an operation cancels it and returns to the main menu; Ctrl+C at
the main menu or end of input (EOF) exits the program. Workers and clients are
cleaned up before the operation ends. Menu 2 does not ask for a path before
opening the dialog.

### Menu 1: scraping

![Example scraping results](docs/screenshots/scrape.svg)

Sources are fetched concurrently within the worker limit. The source table
shows each feed's record count, incremental unique endpoints, and duplicates
against feeds earlier in configured order. Final results use unique
`ip:port` endpoints: the first candidate in active-source order wins, even when
protocols differ. Records for an endpoint with multiple protocols may appear in
source counts, but only one endpoint is saved. Scraped results always have
UNCHECKED status; use menu 2 to check them.

If some sources fail, results from successful sources are still saved and errors
are displayed. If every source fails or no sources are active, the previous
output file is preserved. A valid empty list from a successful source still
produces an empty output file. There are no automatic retries or attempts to
bypass source access restrictions.

### Menu 2: proxy checker

![Example checker results](docs/screenshots/checker.svg)

Select the scraped `proxy.txt` or your own UTF-8 file in the dialog. Canceling
returns to the main menu without changing the previous output. The dialog
requires a desktop session with an active display; in SSH/headless environments,
the program displays an error explaining this limitation. The interactive
dialog has no manual path-entry fallback; use `python main.py check INPUT`
for file-based checking without a desktop.

Proxies without a known protocol are tried in this order:
**HTTP → HTTPS → SOCKS5 → SOCKS4**. Proxies with an explicit protocol or a section
header are tried only with that protocol. In the default `status` validation
mode, the first HTTP 2xx response is recorded as LIVE. The opt-in `ip` mode also
requires a valid IP response body. Redirects, 407 responses, other HTTP errors,
and network failures count as failed attempts. If all attempts fail, the result
is DEAD.

HTTPS means TLS on the connection to the proxy server, distinct from HTTP CONNECT
to an HTTPS destination. The `Https: Yes` column in the older Free Proxy List
table is not treated as evidence of TLS on the proxy connection; an explicit
protocol supplied by the source takes precedence.

The timeout covers the entire **individual protocol attempt**. An input with no
known protocol can take roughly four times the timeout plus cleanup overhead.
Response time uses a monotonic clock, starting at client creation. In `status`
mode, it ends when response headers arrive and the body is not downloaded.
In `ip` mode, it also includes reading and validating the response body within
the same attempt timeout. These values do not measure transfer speed or prove
response integrity. TLS verification stays enabled; the checker does not use
environment proxies or fall back to a direct connection.

Progress shows a spinner, percentage, estimated time remaining, active candidate
count, and up to five recent results plus three active candidates. Protocol
colors are cyan for HTTP, green for HTTPS, yellow for SOCKS4, and magenta for
SOCKS5. Symbols and LIVE/DEAD labels accompany the colors. The summary counts
live candidates out of all candidates checked; the number of unique endpoints
saved may be smaller.

Empty input or a file with no valid proxies preserves the previous `live.txt`.
If checking finishes with every proxy dead, `live.txt` is intentionally replaced
with an empty result. Invalid lines and duplicates are reported; other valid
proxies are still checked.

### Response validation and exit IP

The default `validation_mode` is `status` to preserve compatibility with
existing test URLs. It accepts a 2xx status without checking the body and leaves
`exit_ip` unset. Enable IP validation for a test endpoint that returns its
observed client address:

```bash
python main.py check proxy.txt --validation ip --test-url https://httpbin.org/ip --format json --output live.json
```

IP validation accepts a JSON object with an `origin` or `ip` field, or a plain
text IP address. A comma-separated `origin` must contain valid IP addresses;
the first is recorded as `exit_ip`. Empty, malformed, or oversized responses
are rejected. The decoded body is limited to 64 KiB, and body reads remain
inside the per-attempt timeout. A 2xx HTML error page does not pass IP validation.

`exit_ip` records the address reported by the selected endpoint. It is not an
anonymity rating, an independent identity check, or proof that an untrusted
endpoint's response is genuine. Both LIVE and DEAD checker results receive a
UTC ISO 8601 `checked_at` timestamp. These fields are included in JSON and CSV
exports; the grouped text format and interactive summary retain their existing
layout.

### Menu 3: statistics

![Example statistics](docs/screenshots/stats.svg)

Statistics are read from `live.txt`, so they remain available after restarting
the program and do not trigger network checks. Older files without response-time
metadata show `-` in the timing columns. The timestamp is the file modification
time, not an independent check record; copying or editing the file can change
it. Recheck saved results to determine their current status.

### Menus 4 and 5: settings and exit

![Example settings](docs/screenshots/settings.svg)

![Example source selection](docs/screenshots/sources.svg)

![Example exit panel](docs/screenshots/exit.svg)

If `config.json` does not exist, the program uses defaults without writing a
file. Invalid settings are rejected. Malformed JSON at startup produces an
error message and exit code 1 without overwriting the file. Example configuration:

```json
{
  "timeout": 10.0,
  "concurrency": 50,
  "test_url": "https://httpbin.org/ip",
  "validation_mode": "status",
  "cache_ttl_seconds": 300,
  "active_sources": [
    "source_a", "source_b", "thespeedx", "monosans", "proxifly", "vakhov",
    "maximilianfeix", "proxyscrape", "proxmint", "fusionproxies"
  ]
}
```

The timeout must be greater than 0 and at most 300 seconds; workers must be
between 1 and 1000; the test URL must use HTTP/HTTPS without credentials or spaces.
All ten sources are active in new configurations. **Existing configurations
keep their source selections**: enable new sources through menu 4 → 4.
An empty source list disables every source. `validation_mode` accepts `status`
or `ip`; configurations without this field use `status`. It can be set in the
configuration file or overridden for a headless run with `--validation`.
`cache_ttl_seconds` accepts 0 through 86400; 0 disables checker caching.
The default lifetime for successful checks is 300 seconds. Failed checks are
cached for at most 30 seconds. Cache keys include endpoint, requested protocol,
test URL, and validation mode. SQLite data is stored in `.proxyforge-cache.sqlite3`
in the current working directory and ignored by Git. Menu settings item 5 changes
the TTL.

## Public sources

| Configuration ID | Official source | Format used |
| --- | --- | --- |
| `source_a` | [Geonode](https://geonode.com/free-proxy-list) | JSON API, one page with a limit of 500 records. |
| `source_b` | [Free Proxy List](https://free-proxy-list.net/) | HTML table parsed by column headers, including the older format. |
| `thespeedx` | [TheSpeedX/PROXY-List](https://github.com/TheSpeedX/PROXY-List) | `http.txt`, HTTP only. |
| `monosans` | [monosans/proxy-list](https://github.com/monosans/proxy-list) | `proxies/all.txt`, with protocol prefixes. |
| `proxifly` | [proxifly/free-proxy-list](https://github.com/proxifly/free-proxy-list) | `proxies/all/data.txt`, with protocol prefixes. |
| `vakhov` | [vakhov/fresh-proxy-list](https://github.com/vakhov/fresh-proxy-list) | `http.txt`, HTTP only. |
| `maximilianfeix` | [maximilianfeix/free-proxy-list](https://github.com/maximilianfeix/free-proxy-list) | `all.txt`, with protocol prefixes. |
| `proxyscrape` | [ProxyScrape/free-proxy-list](https://github.com/proxyscrape/free-proxy-list) | `proxies/all/data.txt`, with protocol prefixes. |
| `proxmint` | [proxmint/free-proxy-list](https://github.com/proxmint/free-proxy-list) | `proxies/all.txt`, with protocol prefixes. |
| `fusionproxies` | [FusionProxies/free-proxy-list](https://github.com/FusionProxies/free-proxy-list) | `proxies/all.txt`, with protocol prefixes; collected rather than checked by that feed. |

Fetch URLs are defined in the scraper classes under `proxyforge/scrapers/`.
Counts, available protocols, formats, and source access can change at any time.
Sources may overlap. Additional sources do not guarantee new endpoints or more
live proxies. Text scrapers reject nonempty responses without any valid proxies
so that an HTTP 200 error page is not treated as a successful empty result.
Source bodies are limited to 5 MiB after decompression; an oversized response
fails that source while other successful sources can still be exported.

## File formats

Input accepts `ip:port` or `protocol://ip:port`, including UTF-8 BOM and Windows
newlines. IPv6 addresses require brackets, for example
`socks5://[2001:db8::1]:1080`. Hostnames, proxy authentication, paths, queries,
and inline comments after addresses are not currently supported. Blank lines
and comments beginning with `#` are ignored.

Example `proxy.txt` (documentation addresses, not real proxies):

```text
===== HTTP =====

192.0.2.1:8080
192.0.2.2:3128

===== SOCKS5 =====

192.0.2.3:1080
```

Section headers apply to subsequent lines; an explicit protocol prefix on a
line always takes precedence. Without a header or prefix, the protocol is `None`
and will be detected by the checker. `===== UNKNOWN =====` resets the protocol
to `None`. Unrecognized headers are reported, and lines without a scheme below
them are rejected until the next valid header.

Example `live.txt` with synthetic timings:

```text
===== HTTP =====

# response_time_ms: 125.5
192.0.2.1:8080

===== SOCKS5 =====

# response_time_ms: 80.25
192.0.2.3:1080
```

Timing and source-attribution metadata are written as comments above each
address so proxy lines remain in `ip:port` format. The reader restores these
values, but all input proxies remain UNCHECKED. Invalid metadata is reported
without discarding the next valid proxy; metadata comments apply to the next
address.

`read_proxy_file(path)` returns `ReadResult(proxies, issues, duplicate_count)`.
Input deduplication uses the address/port/protocol combination, allowing explicit
protocol variants to be checked separately. `write_proxy_file(proxies,
path="proxy.txt")` and `write_live_file(results, path="live.txt")` return the
number of unique endpoints saved. LIVE filtering happens before deduplication;
LIVE entries without a known protocol are rejected. Empty sections are omitted.
Empty exports contain `# Tidak ada proxy.` (Indonesian for "No proxies").

Output is written to a temporary file in the destination directory and replaced
atomically. Errors before replacement preserve the previous file. The destination
directory must already exist. File and encoding errors propagate from the I/O
layer and are displayed by the UI.

### Structured and URL exports

Headless commands support these output formats:

| `--format` | Contents |
| --- | --- |
| `txt` | The existing protocol-grouped format, including timing comments for live results. This is the default. |
| `urls` | One `protocol://ip:port` URL per line, with no section headers. Every exported proxy must have a known protocol. |
| `json` | An array of objects with endpoint, source, status, timing, exit IP, and check timestamp fields. |
| `csv` | A header row followed by the same fields as the JSON format. |

JSON and CSV fields are `ip`, `port`, `protocol`, `source`, `status`,
`response_time_ms`, `exit_ip`, `checked_at`, `source_ids`, and `source_count`.
`source_ids` lists every feed that provided the endpoint; CSV joins those IDs with
semicolons. `source` remains the first contributing feed for compatibility.
Optional values use JSON `null` or an empty CSV field. Scraped entries are
UNCHECKED and do not have a check timestamp. Checked entries have a UTC `checked_at`; `exit_ip` is available only
after successful IP validation. Serialized status values are lowercase:
`unchecked`, `live`, and `dead`.

Example JSON record using a documentation address and synthetic measurements:

```json
[
  {
    "ip": "192.0.2.1",
    "port": 8080,
    "protocol": "http",
    "source": "input.txt",
    "status": "live",
    "response_time_ms": 125.5,
    "exit_ip": "198.51.100.5",
    "checked_at": "2026-12-02T10:00:00+00:00",
    "source_ids": ["source_a", "proxmint"],
    "source_count": 2
  }
]
```

For Python callers, `export_proxies(proxies, path, format="json", live_only=False)`
is available from `proxyforge.io.exports`. The same endpoint deduplication rule
applies to every format. When requested, LIVE filtering happens before
deduplication. Exports are serialized before atomic replacement, so an invalid
format or an unknown protocol in a URL export does not overwrite an existing
file. Empty JSON exports contain `[]`; empty CSV exports retain the header;
empty URL exports contain no lines.

## Development and testing

```bash
python -m pytest -q -rs
python -m compileall -q main.py proxyforge tests scripts
```

Tests use `httpx.MockTransport`, temporary files, a mock clock, and mocked Tkinter.
They do not use public proxies. A real Tk root is tested only when Tkinter and
a display are available; otherwise, the test is skipped with an explanation.
`pytest-asyncio` is not required because async tests use `asyncio.run()`.
Headless CLI, export, response-validation, filtering, caching, and source-size
tests also run without public proxy requests or GUI access.

The [CI workflow](.github/workflows/ci.yml) runs on pushes, pull requests, or a
manual trigger, with a Python 3.11 and 3.12 matrix. It installs requirements,
runs pytest in headless mode, and checks the entry point with EOF. The workflow
must be present in a GitHub repository for GitHub Actions to run it.

Project structure:

```text
main.py
bin/proxyforge
proxyforge/
  config.py
  cli.py
  checker/live_checker.py
  core/        # models, worker pool, deduplication, scraping orchestration
  io/          # file readers and writers
  scrapers/    # contract, source parsers, registry
  ui/          # banner, Rich menus/progress, native dialog
scripts/render_examples.py
tests/fixtures/
docs/screenshots/
.github/workflows/ci.yml
```

Core code does not import Rich or Tkinter. `LiveChecker.check_many()` exposes
async callbacks `on_start(index, proxy)` and `on_result(index, result)` for the
UI. `run_pool()` creates only as many tasks as the worker count requires;
results retain input order. Callback or program failures cancel and await the
remaining workers. Each checker attempt owns its client and transport, while
scrapers share a client owned by their caller.

### Adding a source

For text sources with a fixed protocol, subclass `TextListScraper`. This example
shows how to integrate TheSpeedX's SOCKS4 file as a separate source:

```python
from proxyforge.core.models import Protocol
from proxyforge.scrapers.text_sources import TextListScraper

class TheSpeedXSocks4Scraper(TextListScraper):
    source_id = "thespeedx_socks4"
    name = "TheSpeedX (SOCKS4)"
    url = "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks4.txt"
    default_protocol = Protocol.SOCKS4
```

Register the class in `SCRAPERS` in `scrapers/registry.py`, then enable it through
the sources menu. Add its ID to `DEFAULT_SOURCES` if it should be enabled in new
configurations. For JSON/HTML sources, subclass `BaseScraper` and implement
`parse(response)` to return `list[Proxy]`. The inherited `fetch()` handles
requests and HTTP errors, while `ScraperError` isolates one source's failure
from the others. Add MockTransport tests for valid, invalid, empty, and failed
HTTP responses.

### Regenerating terminal examples

```bash
python scripts/render_examples.py
```

The script uses the same UI components and synthetic data with documentation
addresses. It generates self-contained SVGs and text files for each menu under
`docs/screenshots/`, without network requests, GUI access, or changes to the
user's `proxy.txt`, `live.txt`, or configuration. SVGs record terminal renders,
not desktop dialog screenshots. Open them in a browser or read the `.txt` files
if image previews are unavailable.

## Responsible use and limitations

Use the tool only for authorized purposes and follow the terms of the sources
and destination sites. Free public proxies are unstable, may log or modify
traffic, and do not guarantee anonymity. Do not send passwords, tokens, personal
data, or other sensitive information through untrusted proxies. A LIVE result
only means that the test URL returned a successful response during that check.
Users are responsible for how they use the tool and the proxies they select.

Consider local connection limits and service load before increasing the worker
count. Scraping retrieves snapshots, not a provider's entire database. The current
implementation records an exit IP only when IP validation is requested and
succeeds. It does not measure anonymity, support proxy authentication, or
verify arbitrary response content beyond the supported IP response formats.

## Roadmap

Headless commands, structured exports, and opt-in IP response validation are
available now. Retries, resume, and watch mode are planned features.

- Geonode pagination with page limits and delays between requests.
- Check history with timestamps stored separately from file modification times.
- Bounded retries with separate timeout, connection, TLS, and HTTP error reasons.
- Session history and resume support backed by SQLite.
- Protocol and latency filters, result sorting, and periodic watch mode.
- Proxy authentication and further exit IP verification.
- Cross-platform testing and package distribution guidance if needed.

## License

The project code is released under the [MIT License](LICENSE). Proxy lists are
downloaded from third-party sources at runtime; source attribution is provided
in the table above. The project license does not change the licenses or terms
of third-party data.
