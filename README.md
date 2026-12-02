# proxyforge

A Python CLI for collecting free public proxies and checking which ones respond.
Supports HTTP, HTTPS, SOCKS4, and SOCKS5, with numbered menus, a file picker,
concurrent progress reporting, and output grouped by protocol.
Run it directly with `python main.py`; no packaging step is required.

![proxyforge main menu](docs/screenshots/menu.svg)

The documentation images are recordings of Rich components rendered with
**synthetic data**, not claims about public proxy counts, speed, or availability.
Text versions are available in the [terminal examples folder](docs/screenshots/).
The application interface and recorded examples currently use Indonesian.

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
includes Tcl/Tk. Other menus remain available if Tkinter is missing.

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

## Menus

| Number | Action |
| --- | --- |
| 1 | Scrape all active sources, deduplicate endpoints, and save `proxy.txt`. |
| 2 | Open the native file dialog immediately, read the selected file, check proxies, and save live results to `live.txt`. |
| 3 | Read the latest `live.txt` statistics: counts by protocol, available fastest/average response times, and the file timestamp. |
| 4 | Change the timeout, concurrent workers, test URL, and active sources. Valid changes are saved immediately to `config.json`. |
| 5 | Exit with a closing panel. |

Navigate with numbers and Enter. Select 0 to return from a settings submenu.
Ctrl+C during an operation cancels it and returns to the main menu; Ctrl+C at
the main menu or end of input (EOF) exits the program. Workers and clients are
cleaned up before the operation ends. Menu 2 does not ask for a path before
opening the dialog.

### Menu 1: scraping

![Example scraping results](docs/screenshots/scrape.svg)

Sources are fetched concurrently within the worker limit. The source table
shows record counts before global deduplication. Final results use unique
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
the program displays an error explaining this limitation. There is no manual
path-entry fallback.

Proxies without a known protocol are tried in this order:
**HTTP → HTTPS → SOCKS5 → SOCKS4**. Proxies with an explicit protocol or a section
header are tried only with that protocol. The first HTTP 2xx response is recorded
as LIVE; redirects, 407 responses, other HTTP errors, and network failures count
as failed attempts. If all attempts fail, the result is DEAD.

HTTPS means TLS on the connection to the proxy server, distinct from HTTP CONNECT
to an HTTPS destination. The `Https: Yes` column in the older Free Proxy List
table is not treated as evidence of TLS on the proxy connection; an explicit
protocol supplied by the source takes precedence.

The timeout covers the entire **individual protocol attempt**. An input with no
known protocol can take roughly four times the timeout plus cleanup overhead.
Response time uses a monotonic clock, starting at client creation and ending
when response headers arrive. The body is not downloaded, so this value does
not measure transfer speed or prove response integrity. TLS verification stays
enabled; the checker does not use environment proxies or fall back to a direct
connection.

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
  "active_sources": ["source_a", "source_b", "thespeedx", "monosans", "proxifly", "vakhov"]
}
```

The timeout must be greater than 0 and at most 300 seconds; workers must be
between 1 and 1000; the test URL must use HTTP/HTTPS without credentials or spaces.
All six sources are active in new configurations. **Existing configurations
keep their source selections**: enable new sources through menu 4 → 4.
An empty source list disables every source.

## Public sources

| Configuration ID | Official source | Format used |
| --- | --- | --- |
| `source_a` | [Geonode](https://geonode.com/free-proxy-list) | JSON API, one page with a limit of 500 records. |
| `source_b` | [Free Proxy List](https://free-proxy-list.net/) | HTML table parsed by column headers, including the older format. |
| `thespeedx` | [TheSpeedX/PROXY-List](https://github.com/TheSpeedX/PROXY-List) | `http.txt`, HTTP only. |
| `monosans` | [monosans/proxy-list](https://github.com/monosans/proxy-list) | `proxies/all.txt`, with protocol prefixes. |
| `proxifly` | [proxifly/free-proxy-list](https://github.com/proxifly/free-proxy-list) | `proxies/all/data.txt`, with protocol prefixes. |
| `vakhov` | [vakhov/fresh-proxy-list](https://github.com/vakhov/fresh-proxy-list) | `http.txt`, HTTP only. |

Fetch URLs are defined in the scraper classes under `proxyforge/scrapers/`.
Counts, available protocols, formats, and source access can change at any time.
Sources may overlap. Additional sources do not guarantee new endpoints or more
live proxies. Text scrapers reject nonempty responses without any valid proxies
so that an HTTP 200 error page is not treated as a successful empty result.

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

Timing metadata is written as a comment above each address so that proxy lines
remain in `ip:port` format. The reader restores timings, but all input proxies
remain UNCHECKED. Invalid metadata is reported without discarding the next valid
proxy. A timing comment applies to the following address; a header, ordinary
comment, or invalid line breaks that association.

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

## Development and testing

```bash
python -m pytest -q -rs
python -m compileall -q main.py proxyforge tests scripts
```

Tests use `httpx.MockTransport`, temporary files, a mock clock, and mocked Tkinter.
They do not use public proxies. A real Tk root is tested only when Tkinter and
a display are available; otherwise, the test is skipped with an explanation.
`pytest-asyncio` is not required because async tests use `asyncio.run()`.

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
implementation does not measure exit IPs or anonymity, support proxy
authentication, or validate response bodies.

## Roadmap

- Geonode pagination with page limits and delays between requests.
- Check history with timestamps stored separately from file modification times.
- File input through CLI arguments for headless use while keeping the default dialog.
- Proxy authentication and optional exit IP verification.
- Cross-platform testing and package distribution guidance if needed.

## License

The project code is released under the [MIT License](LICENSE). Proxy lists are
downloaded from third-party sources at runtime; source attribution is provided
in the table above. The project license does not change the licenses or terms
of third-party data.
