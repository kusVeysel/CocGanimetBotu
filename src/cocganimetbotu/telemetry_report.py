"""Hesap verilerinden rapor: her hesap klasorune `rapor.html` (grafikler) ve `ozet.json`, koke `index.html`.

Grafikler HTML icinde SVG olarak cizilir (ek kutuphane yok); her grafigin altinda sayilarin tablosu vardir,
fare grafigin ustune gelince degerler gorunur. Acik/koyu tema sistemin ayarini izler.
"""

from __future__ import annotations

import html
import json
import math
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable

from cocganimetbotu.console import duration, num
from cocganimetbotu.telemetry import load_events

W, H = 1280, 720            # oyun ekrani (dokunus koordinatlari bu olcekte)
SESSION_GAP_S = 15 * 60     # kapanmamis oturumda bundan uzun sessizlik oturumu bitirir (bot kapandi)

LABELS = {
    "goblin": "Sinsi Goblin bırakma", "kahraman": "Kahraman bırakma", "kart": "Birlik kartı",
    "dugme": "Düğme", "nokta": "Bulunan nokta (hesap satırı, ödül kartı)",
}


# -- hesaplama -------------------------------------------------------------


def _sessions(events: list[dict]) -> list[dict]:
    """Oturumlar: oturum_basladi -> oturum_bitti. Kapanmamissa son olayda (ya da uzun sessizlikte) biter."""
    out: list[dict] = []
    cur: dict | None = None
    last_t = None
    for e in events:
        t = e["t"]
        if cur is not None and last_t is not None and t - last_t > SESSION_GAP_S:
            cur.update(end=last_t, neden_bitis="kayıt kesildi (bot kapandı)")
            out.append(cur)
            cur = None
        if e["k"] == "oturum_basladi":
            if cur is not None:
                cur.update(end=last_t or t, neden_bitis="kayıt kesildi")
                out.append(cur)
            cur = {"start": t, "neden_baslangic": e.get("neden", "")}
        elif e["k"] in ("oturum_bitti", "hesap_belirlendi") and cur is not None:
            cur.update(end=t, neden_bitis=e.get("neden", "hesap belirlendi"))
            out.append(cur)
            cur = None
        last_t = t
    if cur is not None:
        cur.update(end=last_t, neden_bitis="sürüyor / kayıt kesildi")
        out.append(cur)
    for s in out:
        s["sure_s"] = max(0.0, s["end"] - s["start"])
    return out


def _gain(a: dict) -> dict:
    return a.get("gained_result") or a.get("gained_resources") or {}


def _stats(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    v = sorted(values)
    return {"n": len(v), "min": round(v[0], 2), "medyan": round(statistics.median(v), 2),
            "ort": round(statistics.fmean(v), 2), "max": round(v[-1], 2),
            "ss": round(statistics.pstdev(v), 2) if len(v) > 1 else 0.0}


def _screen_times(events: list[dict], sessions: list[dict]) -> Counter:
    """Ekranlarda gecen sure: bir ekran olayindan sonrakine (ya da oturum sonuna) kadar."""
    ends = sorted(s["end"] for s in sessions)
    out: Counter = Counter()
    screens = [e for e in events if e["k"] == "ekran"]
    for i, e in enumerate(screens):
        nxt = screens[i + 1]["t"] if i + 1 < len(screens) else None
        end = next((x for x in ends if x >= e["t"]), e["t"])
        stop = min(nxt, end) if nxt is not None else end
        out[e["ad"]] += max(0.0, min(stop - e["t"], SESSION_GAP_S))
    return out


def _gaps(taps: list[dict], limit: float) -> list[float]:
    return [b["t"] - a["t"] for a, b in zip(taps, taps[1:]) if 0 <= b["t"] - a["t"] <= limit]


def summarize(events: list[dict]) -> dict:
    sessions = _sessions(events)
    attacks = [e for e in events if e["k"] == "saldiri"]
    counted = [a for a in attacks if a.get("sayildi")]
    taps = [e for e in events if e["k"] == "dokunus"]
    by_kind: dict[str, list[dict]] = defaultdict(list)
    for e in taps:
        by_kind[e.get("tur", "?")].append(e)
    active = sum(s["sure_s"] for s in sessions)
    gains = [_gain(a) for a in counted]
    sides: Counter = Counter()
    for a in counted:
        sides.update(a.get("deploy_sides") or {})
    heroes_found, heroes_ok, heroes_fail, abilities = Counter(), Counter(), Counter(), Counter()
    for a in counted:
        heroes_found.update(a.get("heroes_found") or [])
        heroes_ok.update(a.get("heroes") or [])
        heroes_fail.update(a.get("heroes_failed") or [])
        abilities.update(a.get("abilities") or [])
    goblin = by_kind.get("goblin", [])
    return {
        "hesap_olay_sayisi": len(events),
        "ilk_olay": events[0]["t"] if events else None,
        "son_olay": events[-1]["t"] if events else None,
        "oturumlar": sessions,
        "aktif_sure_s": round(active, 1),
        "saldiri": len(counted),
        "sayilmayan_saldiri": len(attacks) - len(counted),
        "altin": sum(g.get("gold") or 0 for g in gains),
        "iksir": sum(g.get("elixir") or 0 for g in gains),
        "kara": sum(g.get("dark") or 0 for g in gains),
        "sure": {k: _stats([a.get(f) or 0 for a in counted if a.get(f)]) for k, f in (
            ("arama_s", "search_seconds"), ("konuslandirma_s", "deploy_seconds"), ("savas_s", "battle_seconds"),
            ("toplam_s", "seconds"), ("teslim_bekleme_s", "end_wait_s"))},
        "arama_sayisi": _stats([a.get("searches") or 0 for a in counted]),
        "goblin": {"birakilan": sum(a.get("deployed") or 0 for a in counted),
                   "dokunus": sum(a.get("deploy_taps") or 0 for a in counted),
                   "bos_grup": sum(a.get("deploy_misses") or 0 for a in counted),
                   "kenarlar": dict(sides)},
        "kahraman": {h: {"bulundu": heroes_found[h], "birakildi": heroes_ok[h], "birakilamadi": heroes_fail[h],
                         "ozellik": abilities[h]} for h in sorted(heroes_found)},
        "dokunus": {k: len(v) for k, v in sorted(by_kind.items())},
        "dugmeler": dict(Counter(e.get("ad", "?") for e in by_kind.get("dugme", []) + by_kind.get("nokta", []))
                         .most_common()),
        "basili_ms": {k: _stats([e["ms"] for e in v if "ms" in e]) for k, v in by_kind.items()
                      if any("ms" in e for e in v)},
        "goblin_arasi_s": _stats(_gaps(goblin, 1.0)),
        "dokunus_arasi_s": _stats(_gaps(taps, 30.0)),
        "dakikada_dokunus": round(len(taps) / (active / 60), 1) if active else None,
        "surukleme": sum(1 for e in events if e["k"] == "surukleme"),
        "ekran_suresi_s": {k: round(v, 1) for k, v in _screen_times(events, sessions).most_common()},
        "hesap_degisimi": [e for e in events if e["k"] == "hesap_degisimi"],
        "hata": dict(Counter(_short(e.get("mesaj", "")) for e in events if e["k"] == "hata").most_common()),
        "soguma": sum(1 for e in events if e["k"] == "soguma"),
        "akis_koptu": sum(1 for e in events if e["k"] == "akis_koptu"),
    }


def _short(msg: str) -> str:
    """Hata mesajini gruplamak icin: skor gibi degisen sayilar atilir."""
    import re
    return re.sub(r"\(skor [0-9.]+\)|\d+/\d+|\d+(\.\d+)?", "#", msg)[:120]


# -- cizim -----------------------------------------------------------------

CSS = """
.viz-root{color-scheme:light;--surface-1:#ffffff;--page:#f9f9f9;--text-primary:#191919;--text-secondary:#666666;
--grid:#e7e7e7;--axis:#c2c2c2;--border:rgba(11,11,11,0.10);--series-1:#257de0;--series-2:#f47230;--series-3:#00b894;
--seq-1:#cce3fd;--seq-2:#9dc8f7;--seq-3:#6aabf1;--seq-4:#338ced;--seq-5:#2370cd;--seq-6:#1757ac;--seq-7:#0e3d7e}
@media (prefers-color-scheme: dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;
--surface-1:#191919;--page:#0b0b0b;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;
--border:rgba(255,255,255,0.10);--series-1:#338ced;--series-2:#e76624;--series-3:#00a888;
--seq-1:#0e3d7e;--seq-2:#1757ac;--seq-3:#2370cd;--seq-4:#338ced;--seq-5:#6aabf1;--seq-6:#9dc8f7;--seq-7:#cce3fd}}
body{margin:0;background:var(--page);color:var(--text-primary);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1000px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:32px 0 8px}h3{font-size:14px;margin:16px 0 4px}
.sub{color:var(--text-secondary);margin:0 0 16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px}
.tile{background:var(--surface-1);border:1px solid var(--border);border-radius:8px;padding:12px}
.tile .l{color:var(--text-secondary);font-size:12px}.tile .v{font-size:22px;font-weight:600}
.card{background:var(--surface-1);border:1px solid var(--border);border-radius:8px;padding:12px 16px;margin:12px 0}
.card p.note{color:var(--text-secondary);font-size:12px;margin:4px 0 0}
svg{width:100%;height:auto;display:block}svg text{fill:var(--text-secondary);font-size:11px}
.gl{stroke:var(--grid);stroke-width:1}.ax{stroke:var(--axis);stroke-width:1}
.hit{fill:transparent}.hit:hover{fill:var(--grid);fill-opacity:.5}
table{border-collapse:collapse;width:100%;font-size:12px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:3px 8px;border-bottom:1px solid var(--grid)}td.n,th.n{text-align:right}
details summary{cursor:pointer;color:var(--text-secondary);font-size:12px;margin-top:6px}
.legend{display:flex;gap:16px;font-size:12px;color:var(--text-secondary);margin:4px 0}
.legend i{display:inline-block;width:12px;height:3px;border-radius:2px;vertical-align:middle;margin-right:6px}
a{color:var(--series-1)}
"""


def _e(s) -> str:
    return html.escape(str(s))


def _nice_max(v: float, ticks: int = 4) -> float:
    """Eksenin ust siniri: ticks esit adima bolununce adim 1, 2 ya da 5'in 10 kati olur (tam sayilar tam kalir)."""
    if v <= 0:
        return float(ticks)
    raw = v / ticks
    e = 10 ** math.floor(math.log10(raw))
    step = next(m * e for m in (1, 2, 5, 10) if raw <= m * e)
    if step < 1 and v >= ticks:
        step = 1.0
    return step * ticks


def _dec(v: float) -> str:
    """Turkce ondalik: 12.5 -> 12,5."""
    return f"{v:g}".replace(".", ",")


def _tick(v: float) -> str:
    if abs(v) >= 1_000_000:
        return f"{_dec(round(v / 1_000_000, 2))} M"
    if abs(v) >= 10_000:
        return f"{_dec(round(v / 1000, 1))} B"
    return _dec(round(v, 3))


def _col_path(x: float, y: float, w: float, base: float, r: float = 4) -> str:
    """Ust ucu yuvarlak, tabani kare sutun."""
    h = base - y
    r = min(r, h, w / 2)
    if h <= 0:
        return ""
    return (f"M{x:.1f},{base:.1f}V{y + r:.1f}Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f}H{x + w - r:.1f}"
            f"Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f}V{base:.1f}Z")


def _bar_path(x0: float, y: float, w: float, h: float, r: float = 4) -> str:
    """Sag ucu yuvarlak, tabani (sol) kare yatay cubuk."""
    r = min(r, w, h / 2)
    if w <= 0:
        return ""
    x1 = x0 + w
    return (f"M{x0:.1f},{y:.1f}H{x1 - r:.1f}Q{x1:.1f},{y:.1f} {x1:.1f},{y + r:.1f}V{y + h - r:.1f}"
            f"Q{x1:.1f},{y + h:.1f} {x1 - r:.1f},{y + h:.1f}H{x0:.1f}Z")


def _table(head: list[str], rows: Iterable[list], numeric: set[int] = frozenset()) -> str:
    th = "".join(f'<th class="{"n" if i in numeric else ""}">{_e(h)}</th>' for i, h in enumerate(head))
    body = "".join("<tr>" + "".join(f'<td class="{"n" if i in numeric else ""}">{_e(c)}</td>'
                                    for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"


def columns(labels: list[str], values: list[float], unit: str = "", height: int = 220, fmt=None) -> str:
    """Tek serili sutun grafigi (saatler, histogram)."""
    fmt = fmt or _dec
    w, ml, mr, mt, mb = 720, 48, 8, 10, 28
    pw, ph = w - ml - mr, height - mt - mb
    top = _nice_max(max(values, default=0))
    n = max(len(values), 1)
    band = pw / n
    bw = min(24.0, band * 0.7)
    out = [f'<svg viewBox="0 0 {w} {height}" role="img">']
    for i in range(5):
        v = top * i / 4
        y = mt + ph - ph * v / top
        out.append(f'<line class="{"ax" if i == 0 else "gl"}" x1="{ml}" x2="{w - mr}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<text x="{ml - 6}" y="{y + 4:.1f}" text-anchor="end">{_tick(v)}</text>')
    step = max(1, math.ceil(n / 24))
    for i, (lab, v) in enumerate(zip(labels, values)):
        cx = ml + band * (i + 0.5)
        y = mt + ph - ph * v / top
        out.append(f'<path d="{_col_path(cx - bw / 2, y, bw, mt + ph)}" fill="var(--series-1)"/>')
        out.append(f'<rect class="hit" x="{cx - band / 2:.1f}" y="{mt}" width="{band:.1f}" height="{ph}">'
                   f'<title>{_e(lab)}: {_e(fmt(v))}{_e(unit)}</title></rect>')
        if i % step == 0:
            out.append(f'<text x="{cx:.1f}" y="{height - 10}" text-anchor="middle">{_e(lab)}</text>')
    out.append("</svg>")
    return "".join(out)


def hbars(items: list[tuple[str, float]], unit: str = "", fmt=None) -> str:
    """Tek serili yatay cubuklar (dugmeler, ekranlar, kenarlar); deger cubugun ucunda."""
    fmt = fmt or _dec
    if not items:
        return '<p class="note">Veri yok.</p>'
    w, label_w, row, mr = 720, 230, 22, 90
    height = row * len(items) + 8
    top = max(v for _, v in items) or 1
    pw = w - label_w - mr
    out = [f'<svg viewBox="0 0 {w} {height}" role="img">']
    out.append(f'<line class="ax" x1="{label_w}" x2="{label_w}" y1="0" y2="{height}"/>')
    for i, (lab, v) in enumerate(items):
        y = 4 + i * row
        bw = pw * v / top
        out.append(f'<text x="{label_w - 8}" y="{y + 14}" text-anchor="end">{_e(lab)}</text>')
        out.append(f'<path d="{_bar_path(label_w, y + 3, bw, 14)}" fill="var(--series-1)"/>')
        out.append(f'<text x="{label_w + bw + 6:.1f}" y="{y + 14}">{_e(fmt(v))}{_e(unit)}</text>')
        out.append(f'<rect class="hit" x="0" y="{y}" width="{w}" height="{row}"><title>{_e(lab)}: '
                   f'{_e(fmt(v))}{_e(unit)}</title></rect>')
    out.append("</svg>")
    return "".join(out)


def histogram(values: list[float], bins: int, unit: str, lo: float | None = None, hi: float | None = None,
              digits: int = 2) -> tuple[str, list[list]]:
    if not values:
        return '<p class="note">Veri yok.</p>', []
    lo = min(values) if lo is None else lo
    hi = max(values) if hi is None else hi
    if hi <= lo:
        hi = lo + 1
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in values:
        if lo <= v <= hi:
            counts[min(int((v - lo) / width), bins - 1)] += 1
    labels = [_dec(round(lo + i * width, digits)) for i in range(bins)]
    rows = [[f"{_dec(round(lo + i * width, digits))}–{_dec(round(lo + (i + 1) * width, digits))} {unit}", c]
            for i, c in enumerate(counts)]
    return columns(labels, counts, " kez"), rows


def int_histogram(values: list[int], unit: str) -> tuple[str, list[list]]:
    """Tam sayilar icin (or. arama sayisi): her deger bir sutun."""
    if not values:
        return '<p class="note">Veri yok.</p>', []
    c = Counter(values)
    keys = list(range(min(c), max(c) + 1))
    return columns([str(k) for k in keys], [c[k] for k in keys], " kez"), [[f"{k} {unit}", c[k]] for k in keys]


def lines(series: list[tuple[str, str, list[tuple[float, float]]]], height: int = 240) -> str:
    """Zaman serisi (en fazla 3 seri, tek eksen): [(ad, renk degiskeni, [(t, deger)])]."""
    pts = [p for _, _, s in series for p in s]
    if not pts:
        return '<p class="note">Veri yok.</p>'
    w, ml, mr, mt, mb = 720, 56, 16, 10, 28
    pw, ph = w - ml - mr, height - mt - mb
    t0, t1 = min(p[0] for p in pts), max(p[0] for p in pts)
    if t1 <= t0:
        t1 = t0 + 1
    top = _nice_max(max(p[1] for p in pts))

    def X(t):
        return ml + pw * (t - t0) / (t1 - t0)

    def Y(v):
        return mt + ph - ph * v / top
    out = [f'<div class="legend">' + "".join(f'<span><i style="background:var({c})"></i>{_e(n)}</span>'
                                             for n, c, _ in series) + "</div>",
           f'<svg viewBox="0 0 {w} {height}" role="img">']
    for i in range(5):
        v = top * i / 4
        out.append(f'<line class="{"ax" if i == 0 else "gl"}" x1="{ml}" x2="{w - mr}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>')
        out.append(f'<text x="{ml - 6}" y="{Y(v) + 4:.1f}" text-anchor="end">{_tick(v)}</text>')
    for i in range(5):
        t = t0 + (t1 - t0) * i / 4
        anchor = "start" if i == 0 else "end" if i == 4 else "middle"
        out.append(f'<text x="{X(t):.1f}" y="{height - 10}" text-anchor="{anchor}">'
                   f'{time.strftime("%d.%m %H:%M", time.localtime(t))}</text>')
    for name, color, s in series:
        if not s:
            continue
        d = " ".join(f"{X(t):.1f},{Y(v):.1f}" for t, v in s)
        out.append(f'<polyline points="{d}" fill="none" stroke="var({color})" stroke-width="2" '
                   f'stroke-linejoin="round" stroke-linecap="round"/>')
        t, v = s[-1]
        out.append(f'<circle cx="{X(t):.1f}" cy="{Y(v):.1f}" r="4" fill="var({color})" stroke="var(--surface-1)" '
                   f'stroke-width="2"/>')
        for t, v in s:
            out.append(f'<circle class="hit" cx="{X(t):.1f}" cy="{Y(v):.1f}" r="7"><title>{_e(name)} '
                       f'{time.strftime("%d.%m %H:%M", time.localtime(t))}: {num(v)}</title></circle>')
    out.append("</svg>")
    return "".join(out)


def heatmap(points: list[tuple[float, float]], cell: int = 20) -> str:
    """Ekran (1280x720) uzerinde dokunus yogunlugu: koyu = cok dokunus."""
    if not points:
        return '<p class="note">Veri yok.</p>'
    cols, rows = W // cell, H // cell
    grid: Counter = Counter()
    for x, y in points:
        grid[(min(int(x // cell), cols - 1), min(int(y // cell), rows - 1))] += 1
    top = max(grid.values())
    scale = 720 / W
    out = [f'<svg viewBox="0 0 720 {H * scale:.0f}" role="img">',
           f'<rect x="0" y="0" width="720" height="{H * scale:.0f}" fill="none" class="ax"/>']
    for (cx, cy), n in grid.items():
        step = 1 + min(6, int(6 * math.log1p(n) / math.log1p(top)))
        out.append(f'<rect x="{cx * cell * scale:.1f}" y="{cy * cell * scale:.1f}" width="{cell * scale - 1:.1f}" '
                   f'height="{cell * scale - 1:.1f}" rx="2" fill="var(--seq-{step})"><title>x {cx * cell}–'
                   f'{cx * cell + cell}, y {cy * cell}–{cy * cell + cell}: {n} dokunuş</title></rect>')
    out.append("</svg>")
    legend = "".join(f'<i style="background:var(--seq-{i});width:18px;height:10px"></i>' for i in range(1, 8))
    return "".join(out) + f'<div class="legend"><span>az</span><span>{legend}</span><span>çok (logaritmik)</span></div>'


# -- sayfa -----------------------------------------------------------------


def _card(title: str, body: str, note: str = "", table: str = "") -> str:
    t = f"<details><summary>Tablo</summary>{table}</details>" if table else ""
    n = f'<p class="note">{note}</p>' if note else ""
    return f'<div class="card"><h3>{_e(title)}</h3>{body}{n}{t}</div>'


def _tiles(items: list[tuple[str, str]]) -> str:
    return '<div class="tiles">' + "".join(
        f'<div class="tile"><div class="l">{_e(l)}</div><div class="v">{_e(v)}</div></div>' for l, v in items) + "</div>"


def _ts(t: float | None) -> str:
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(t)) if t else "-"


def _page(title: str, sub: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{_e(title)}</title><style>{CSS}</style></head>'
            f'<body class="viz-root"><main><h1>{_e(title)}</h1><p class="sub">{_e(sub)}</p>{body}</main></body></html>')


def account_page(name: str, events: list[dict], s: dict) -> str:
    attacks = [e for e in events if e["k"] == "saldiri" and e.get("sayildi")]
    taps = [e for e in events if e["k"] == "dokunus"]
    parts: list[str] = []
    sess = s["oturumlar"]
    parts.append(_tiles([
        ("Aktif süre (oyun açık)", duration(s["aktif_sure_s"])),
        ("Oturum", num(len(sess))),
        ("Saldırı", num(s["saldiri"])),
        ("Altın", num(s["altin"])), ("İksir", num(s["iksir"])), ("Kara iksir", num(s["kara"])),
        ("Dokunuş", num(len(taps))),
        ("Dakikada dokunuş", f"{s['dakikada_dokunus']:g}" if s["dakikada_dokunus"] else "-"),
    ]))

    # Oturumlar
    parts.append("<h2>Oturumlar</h2>")
    rows = [[_ts(x["start"]), _ts(x["end"]), duration(x["sure_s"]), x.get("neden_baslangic", ""),
             x.get("neden_bitis", "")] for x in sess]
    parts.append(_card("Oturum süreleri (sırayla)", columns([str(i + 1) for i in range(len(sess))],
                                                            [round(x["sure_s"] / 60, 1) for x in sess], " dk",
                               fmt=_dec),
                       "Oturum: oyunun bu hesapta açık olduğu süre (açılış/hesaba geçiş → hesap değişimi, soğuma "
                       "ya da botun durması). Sütunlar dakika.",
                       _table(["Başladı", "Bitti", "Süre", "Neden başladı", "Neden bitti"], rows)))
    hours = Counter(int(time.strftime("%H", time.localtime(a["t"]))) for a in attacks)
    parts.append(_card("Saatlere göre saldırı", columns([f"{h:02d}" for h in range(24)],
                                                        [hours[h] for h in range(24)], " saldırı"),
                       "Günün hangi saatinde kaç saldırı yapıldı.",
                       _table(["Saat", "Saldırı"], [[f"{h:02d}:00", hours[h]] for h in range(24)], {1})))

    # Saldirilar
    parts.append("<h2>Saldırılar</h2>")
    srows = [[k.replace("_s", ""), st.get("n", 0), st.get("min", "-"), st.get("medyan", "-"), st.get("ort", "-"),
              st.get("max", "-"), st.get("ss", "-")] for k, st in s["sure"].items()]
    parts.append(_card("Süreler (saniye)", _table(["Aşama", "Saldırı", "En az", "Medyan", "Ortalama", "En çok",
                                                   "Std. sapma"], srows, {1, 2, 3, 4, 5, 6}),
                       "arama: Eşleşme Bul → saldırılacak üs; konuşlandırma: ilk goblin → son kahraman özelliği; "
                       "savaş: konuşlandırma başı → sonuç ekranı; toplam: arama başı → köye dönüş; teslim_bekleme: "
                       "son birlikten Teslim Ol'a kadar seçilen rastgele süre."))
    body, rows = histogram([a["seconds"] for a in attacks if a.get("seconds")], 12, "sn", digits=0)
    parts.append(_card("Saldırı başına toplam süre", body, "Kaç saldırının ne kadar sürdüğü (saniye aralıkları).",
                       _table(["Süre", "Saldırı"], rows, {1})))
    body, rows = int_histogram([a.get("searches") or 0 for a in attacks], "arama")
    parts.append(_card("Saldırı başına arama (İleri dahil)", body, "", _table(["Arama", "Saldırı"], rows, {1})))
    loot = [(a["t"], (_gain(a).get("gold") or 0)) for a in attacks]
    elix = [(a["t"], (_gain(a).get("elixir") or 0)) for a in attacks]
    parts.append(_card("Saldırı başına ganimet", lines([("Altın", "--series-1", loot), ("İksir", "--series-2", elix)]),
                       "Her nokta bir saldırı.",
                       _table(["Zaman", "Altın", "İksir", "Kara", "Arama", "Süre (sn)", "Bitiş"],
                              [[_ts(a["t"]), num(_gain(a).get("gold")), num(_gain(a).get("elixir")),
                                num(_gain(a).get("dark")), a.get("searches"), a.get("seconds"), a.get("end_reason")]
                               for a in attacks], {1, 2, 3, 4, 5})))
    home = [e for e in events if e["k"] == "koy" and (e.get("guven") or 0) >= 0.75]
    parts.append(_card("Köydeki kaynaklar", lines([
        ("Altın", "--series-1", [(e["t"], e["altin"]) for e in home if e.get("altin") is not None]),
        ("İksir", "--series-2", [(e["t"], e["iksir"]) for e in home if e.get("iksir") is not None])]),
        "Her köye dönüşte okunan değer (güvenle okunanlar)."))

    # Birlikler
    parts.append("<h2>Birlik dağılımı</h2>")
    g = s["goblin"]
    parts.append(_tiles([("Bırakılan goblin", num(g["birakilan"])), ("Goblin dokunuşu", num(g["dokunus"])),
                         ("Boş grup (birlik çıkmadı)", num(g["bos_grup"]))]))
    sides = sorted(g["kenarlar"].items(), key=lambda kv: -kv[1])
    parts.append(_card("Kenarlara göre goblin dokunuşu", hbars(sides, " dokunuş", fmt=num), "",
                       _table(["Kenar", "Dokunuş"], [[k, v] for k, v in sides], {1})))
    hero_rows = [[h, v["bulundu"], v["birakildi"], v["birakilamadi"], v["ozellik"],
                  f"%{100 * v['birakildi'] / v['bulundu']:.0f}" if v["bulundu"] else "-"]
                 for h, v in s["kahraman"].items()]
    parts.append(_card("Kahramanlar: bırakılma oranı",
                       hbars([(r[0], round(100 * r[2] / r[1], 1) if r[1] else 0) for r in hero_rows],
                             fmt=lambda v: f"%{v:g}"),
                       "Kahramanın birlik çubuğunda bulunduğu saldırıların yüzde kaçında sahaya bırakıldı.",
                       _table(["Kahraman", "Bulundu", "Bırakıldı", "Bırakılamadı", "Özellik", "Oran"], hero_rows,
                              {1, 2, 3, 4})))
    field = [(e["x"], e["y"]) for e in taps if e.get("tur") in ("goblin", "kahraman")]
    parts.append(_card("Sahaya bırakma noktaları (goblin + kahraman)", heatmap(field),
                       "Oyun ekranı 1280×720; her hücre 20×20 px. Fareyle hücrenin dokunuş sayısı görünür."))

    # Dokunuslar
    parts.append("<h2>Dokunuşlar</h2>")
    kinds = sorted(s["dokunus"].items(), key=lambda kv: -kv[1])
    parts.append(_card("Dokunuş türleri", hbars([(LABELS.get(k, k), v) for k, v in kinds], "", fmt=num), "",
                       _table(["Tür", "Sayı"], [[LABELS.get(k, k), v] for k, v in kinds], {1})))
    buttons = list(s["dugmeler"].items())
    parts.append(_card("Düğmelere göre dokunuş", hbars(buttons[:25], "", fmt=num),
                       "Botun dokunduğu her düğme (ilk 25; hepsi tabloda). Hesap satırları `account.*`.",
                       _table(["Düğme", "Dokunuş"], buttons, {1})))
    ui = [(e["x"], e["y"]) for e in taps if e.get("tur") in ("dugme", "nokta", "kart")]
    parts.append(_card("Düğme ve kart dokunuşlarının ekrandaki yeri", heatmap(ui, cell=16),
                       "Her düğmeye ortasının ±10 px çevresinde rastgele dokunulur; kartlara da öyle."))
    for kind in ("goblin", "kart", "kahraman"):
        ms = [e["ms"] for e in taps if e.get("tur") == kind and "ms" in e]
        if ms:
            body, rows = histogram(ms, 12, "ms", digits=0)
            parts.append(_card(f"Basılı tutma süresi: {LABELS[kind]}", body, "",
                               _table(["Süre", "Dokunuş"], rows, {1})))
    goblin = [e for e in taps if e.get("tur") == "goblin"]
    body, rows = histogram(_gaps(goblin, 0.5), 15, "sn", lo=0.0, hi=0.5)
    parts.append(_card("İki goblin dokunuşu arası", body,
                       "Aynı grup içindeki ardışık dokunuşlar (0,5 sn üstü grup arası beklemeler dışarıda).",
                       _table(["Aralık", "Sayı"], rows, {1})))
    ui_taps = [e for e in taps if e.get("tur") in ("dugme", "nokta")]
    body, rows = histogram(_gaps(ui_taps, 20.0), 20, "sn", lo=0.0, hi=20.0, digits=1)
    parts.append(_card("İki düğme dokunuşu arası", body, "20 sn'ye kadar olan aralıklar.",
                       _table(["Aralık", "Sayı"], rows, {1})))
    tap_hours = Counter(int(time.strftime("%H", time.localtime(e["t"]))) for e in taps)
    parts.append(_card("Saatlere göre dokunuş", columns([f"{h:02d}" for h in range(24)],
                                                        [tap_hours[h] for h in range(24)], " dokunuş"), "",
                       _table(["Saat", "Dokunuş"], [[f"{h:02d}:00", tap_hours[h]] for h in range(24)], {1})))

    # Ekranlar
    parts.append("<h2>Ekranlar</h2>")
    screens = [(k, round(v / 60, 1)) for k, v in s["ekran_suresi_s"].items()]
    parts.append(_card("Ekranlarda geçen süre", hbars(screens[:20], " dk"),
                       "Botun hangi ekranda ne kadar kaldığı (dakika).",
                       _table(["Ekran", "Dakika"], screens, {1})))

    # Sorunlar
    parts.append("<h2>Hesap değişimleri ve sorunlar</h2>")
    sw = s["hesap_degisimi"]
    parts.append(_tiles([("Bu hesaptan çıkış", num(len(sw))),
                         ("Ortalama değişim süresi", f"{statistics.fmean(x.get('sure_s', 0) for x in sw):.0f} sn"
                          if sw else "-"),
                         ("Soğuma", num(s["soguma"])), ("Görüntü akışı koptu", num(s["akis_koptu"])),
                         ("Hata", num(sum(s["hata"].values())))]))
    if s["hata"]:
        parts.append(_card("Hatalar (benzerleri birlikte)", _table(["Hata", "Kez"], list(s["hata"].items()), {1})))
    return _page(f"{name} · hesap verileri", f"{_ts(s['ilk_olay'])} – {_ts(s['son_olay'])} · "
                 f"{num(s['hesap_olay_sayisi'])} olay · oluşturuldu {_ts(time.time())}", "".join(parts))


def index_page(summaries: dict[str, dict]) -> str:
    names = sorted(summaries, key=lambda n: (len(n), n))
    rows = [[n, duration(s["aktif_sure_s"]), len(s["oturumlar"]), s["saldiri"], num(s["altin"]), num(s["iksir"]),
             num(s["kara"]), _ts(s["son_olay"])] for n, s in ((n, summaries[n]) for n in names)]
    link = "".join(f'<li><a href="{_e(n)}/rapor.html">{_e(n)}</a></li>' for n in names)
    body = (_tiles([("Hesap", num(len(names))),
                    ("Toplam saldırı", num(sum(s["saldiri"] for s in summaries.values()))),
                    ("Toplam altın", num(sum(s["altin"] for s in summaries.values()))),
                    ("Toplam iksir", num(sum(s["iksir"] for s in summaries.values()))),
                    ("Toplam aktif süre", duration(sum(s["aktif_sure_s"] for s in summaries.values())))])
            + _card("Hesaplara göre saldırı", hbars([(n, summaries[n]["saldiri"]) for n in names], " saldırı"))
            + _card("Hesaplara göre aktif süre", hbars([(n, round(summaries[n]["aktif_sure_s"] / 3600, 2))
                                                         for n in names], " sa"))
            + _card("Hesaplar", _table(["Hesap", "Aktif süre", "Oturum", "Saldırı", "Altın", "İksir", "Kara",
                                        "Son olay"], rows, {2, 3, 4, 5, 6}))
            + f'<div class="card"><h3>Hesap raporları</h3><ul>{link}</ul></div>')
    return _page("Hesap verileri", f"oluşturuldu {_ts(time.time())}", body)


def build(root: Path, accounts: Iterable[str] | None = None) -> list[Path]:
    """Hesap klasorlerinin raporlarini (yeniden) yazar; `accounts` verilirse yalnizca onlarinkini. index her zaman."""
    if not root.exists():
        return []
    folders = sorted(p for p in root.iterdir() if (p / "olaylar").is_dir())
    want = set(accounts) if accounts is not None else None
    written: list[Path] = []
    summaries: dict[str, dict] = {}
    for f in folders:
        summary_file = f / "ozet.json"
        if want is not None and f.name not in want and summary_file.exists():
            try:
                summaries[f.name] = json.loads(summary_file.read_text(encoding="utf-8"))
                continue
            except json.JSONDecodeError:
                pass
        events = load_events(f)
        s = summarize(events)
        summaries[f.name] = s
        summary_file.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        (f / "rapor.html").write_text(account_page(f.name, events, s), encoding="utf-8")
        written.append(f / "rapor.html")
    if summaries:
        (root / "index.html").write_text(index_page(summaries), encoding="utf-8")
        written.append(root / "index.html")
    return written
