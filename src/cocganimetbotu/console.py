"""Terminal gorunumu: baslangic paneli, sayi bicimi ve koşu sonu ozet tablosu (rich)."""

from __future__ import annotations

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

console = Console(stderr=True, highlight=False)


def num(value: int | float | None) -> str:
    """1234567 -> '1.234.567' (bilinmeyen: '?')."""
    return "?" if value is None else f"{int(value):,}".replace(",", ".")


def duration(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h} sa {m:02d} dk" if h else f"{m} dk {s:02d} sn"


def banner(target: str, threshold: int, device: str, accounts: str = "kapalı (tek hesap)") -> None:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim")
    grid.add_column()
    grid.add_row("Hedef", target)
    grid.add_row("Eşik", f"{num(threshold)} altın+iksir")
    grid.add_row("Ordu", "Sinsi Goblin dört kenara rastgele, sonra kahramanlar + özellikleri")
    grid.add_row("Hesaplar", accounts)
    grid.add_row("Cihaz", device)
    grid.add_row("Notlar", "notlar/ (uyarı, hata, hesap değişimi)")
    grid.add_row("Durdurmak", "Ctrl+C")
    console.print(Panel(grid, title="[b]CocGanimetBotu[/b] · Sinsi Goblin ganimet botu", title_align="left",
                        border_style="magenta", box=box.ROUNDED, expand=False, padding=(1, 2)))


def summary(result, stats: dict[str, int], elapsed_s: float) -> None:
    """Kosu sonu: kazanc, verim ve sureler."""
    st = result.stats
    hist = st.history
    hours = elapsed_s / 3600 if elapsed_s > 0 else 0
    per_hour = (st.gold + st.elixir) / hours if hours else 0

    def avg(key: str) -> float:
        vals = [getattr(r, key) for r in hist if getattr(r, key)]
        return sum(vals) / len(vals) if vals else 0.0

    t = Table(box=box.SIMPLE_HEAVY, show_header=False, padding=(0, 2))
    t.add_column(style="dim")
    t.add_column(justify="right")
    t.add_row("Saldırı", f"[b]{st.attacks}[/b]  ({st.searches} arama)")
    t.add_row("Altın", f"[yellow]{num(st.gold)}[/yellow]")
    t.add_row("İksir", f"[magenta]{num(st.elixir)}[/magenta]")
    t.add_row("Kara iksir", num(st.dark))
    t.add_row("Süre", duration(elapsed_s))
    t.add_row("Saatte altın+iksir", f"[b green]{num(per_hour)}[/b green]")
    if hist:
        t.add_row("Ortalama saldırı", f"{avg('seconds'):.0f} sn (yerleştirme {avg('deploy_seconds'):.1f} sn)")
    if getattr(result, "account_switches", 0):
        t.add_row("Hesap değişimi", str(result.account_switches))
    t.add_row("Hata / kurtarma", f"{result.errors} / {stats.get('recoveries', 0)}")
    style = "green" if result.errors == 0 else "yellow"
    console.print(Panel(t, title=f"[b]Koşu bitti[/b] · {result.stop_reason}", title_align="left",
                        border_style=style, box=box.ROUNDED, expand=False))
