"""Banner terminal dengan fallback untuk lebar layar kecil."""

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

BANNER = r""" ____  ____   ___  __  ____   ______ ___  ____   ____ _____
|  _ \|  _ \ / _ \ \ \/ /\ \ / / ___/ _ \|  _ \ / ___| ____|
| |_) | |_) | | | | \  /  \ V / |_ | | | | |_) | |  _|  _|
|  __/|  _ <| |_| | /  \   | ||  _|| |_| |  _ <| |_| | |___
|_|   |_| \_\\___/ /_/\_\  |_||_|   \___/|_| \_\\____|_____|"""


def show_banner(console: Console) -> None:
    title = BANNER if console.width >= 64 else "PROXYFORGE"
    console.print(Text(title, style="bold cyan"))
    console.print(Panel(
        Text("Proxy publik: scrape, periksa, simpan.\n"
             "HTTP / HTTPS / SOCKS4 / SOCKS5"),
        title="proxyforge", border_style="cyan", expand=False,
    ))
