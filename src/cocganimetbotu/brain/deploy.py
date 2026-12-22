"""Sinsi Goblin ve kahraman konuslandirma: haritanin dort kenarina, kirmizi sinirin hemen disinda rastgele noktalara.

  - Kartlar birlik cubugunda sablonla bulunur (perception/troop_bar.py); hicbir kart konumu ya da sirasi sabit
    degildir. Goblin karti yoksa konuslandirma yapilmaz (DeployReport.goblin_missing).

  - Kenarlar ve kenar uzerindeki noktalar her saldirida rastgele; her kenar goblinlerin dortte birini alir.
  - Sinir, kesif karesindeki ince kirmizi cizgiden (DeployZone) okunur; cizgi gorulmeyen acida tahmin + pay.
  - Yasak bolgeye dokunmak birlik birakmaz; birakilip birakilmadigi birlik kartindaki sayacin (x117)
    GORUNTUSUNUN degismesinden anlasilir (kucuk rakamlari okumak guvenilir degil). Bir kenarda hic birlik
    cikmazsa o kenar disari kayar.
  - Kart griye donunce tum birlikler birakilmistir.
  - Goblinlerden sonra kahramanlar AYNI YERE birakilir: goblinlerin cikabildigi noktalardan rastgele biri secilir,
    her kahraman onun +-10 px cevresinde rastgele bir noktaya. Kart secilince secim oturana kadar beklenir;
    birakildigi, secimin kalkmasi VE kart resminin degismesinden anlasilir. Tutmazsa yeni rastgele bir yer
    secilir (sonraki kahramanlar da oraya). Hepsi birakilinca her kahramanin kartina bir kez dokunularak
    ozelligi kullanilir. Kahraman bulunamazsa ya da birakilamazsa yalnizca uyari verilir.
  - Sureler ve grup boylari sabit degil: her dokunusta/grupta verilen araliktan rastgele secilir. Karta dokunus
    kartin ortasinin +-card_spread_px (10 px) cevresinde rastgele bir noktaya yapilir.
Denenip birakilanlar (2026-11-30): sabit yonlerde tek nokta / yay (zone, yayma), surukleme, depolara yonelik
hedefleme ve bina basi kucuk gruplar.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Callable

import cv2
import numpy as np
from loguru import logger

from cocganimetbotu.geometry import NPoint, Rect
from cocganimetbotu.perception.deploy_zone import DeployZone
from cocganimetbotu.perception.digits import DigitReader, text_mask
from cocganimetbotu.perception.troop_bar import (
    COUNT_BOX,
    FACE_BOX,
    SELECT_EDGE_X,
    SELECT_EDGE_Y,
    Card,
    TroopBar,
    card_empty,
)

REF = (1280, 720)


def _r(x1: int, y1: int, x2: int, y2: int) -> Rect:
    return Rect.from_px(x1, y1, x2 - 1, y2 - 1, REF)


# Dokunulmamasi gereken arayuz bolgeleri (kesif + savas ekrani).
NO_TAP_ZONES: tuple[Rect, ...] = (
    _r(0, 576, 1280, 720),        # birlik cubugu
    _r(0, 496, 620, 576),         # Savasi Bitir / Teslim Ol, Orduyu Guclendir, kahraman bilgisi
    _r(1040, 446, 1280, 576),     # Ileri / Toplam Hasar
    _r(0, 0, 350, 210),           # rakip adi + mevcut ganimet
    _r(980, 0, 1280, 165),        # kendi kaynaklarimiz
    _r(500, 0, 790, 78),          # sayac
)
SCREEN_MARGIN = 12 / REF[0]

# Kesif kamerasinda koy haritasinin merkezi.
MAP_CENTER: NPoint = (640 / REF[0], 318 / REF[1])
CHANGE_PIXELS = 12      # sayac maskesinde bu kadar piksel degisirse birlik birakilmistir
CARD_CHANGE = 12.0      # kart resminde ortalama renk farki: secili <-> secili degil ~25, ayni durum < 4
CARD_STILL = 5.0        # art arda iki karede kart resmi bundan az degisiyorsa animasyon bitmistir


def tappable(p: NPoint) -> bool:
    x, y = p
    if not (SCREEN_MARGIN <= x <= 1 - SCREEN_MARGIN and SCREEN_MARGIN <= y <= 1 - SCREEN_MARGIN):
        return False
    return not any(z.contains(p) for z in NO_TAP_ZONES)


def count_roi(frame: np.ndarray, card: Card) -> Rect:
    """Kartin "x117" sayacinin bolgesi (normalize)."""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = card.box(frame, COUNT_BOX)
    return Rect.from_px(x1, y1, x2 - 1, y2 - 1, (w, h))


def count_signature(frame: np.ndarray, card: Card) -> np.ndarray:
    x1, y1, x2, y2 = card.box(frame, COUNT_BOX)
    return text_mask(frame[y1:y2, x1:x2], "white") > 0


def slot_empty(frame: np.ndarray, card: Card) -> bool:
    """Bos kart gri tonludur (doygunluk ~0); dolu kart ~110."""
    return card_empty(frame, card)


def _edge_strip(frame: np.ndarray, card: Card, x1: int, x2: int) -> float:
    bx1, by1, bx2, by2 = card.box(frame, (x1, SELECT_EDGE_Y[0], x2 + 1, SELECT_EDGE_Y[1]))
    strip = frame[by1:by2, bx1:bx2].astype(np.int16)
    return float(strip.min(axis=2).mean(axis=0).max()) if strip.size else 0.0


def selected_edge(frame: np.ndarray, card: Card) -> float:
    """Secili kartin ince (2-3 px) beyaz cercevesi: sol VE sag kenar seridindeki en beyaz sutun (sutun boyunca
    ortalama en kucuk kanal). Secili kart ~245, degilse en fazla ~110. Iki kenar birden aranir: secili kart
    buyudugu icin sag cercevesi komsu kartin sol seridine tasiyor."""
    lo, hi = SELECT_EDGE_X
    return min(_edge_strip(frame, card, -hi, -lo), _edge_strip(frame, card, lo, hi))


def slot_selected(frame: np.ndarray, card: Card) -> bool:
    """Secili kartin sol kenari beyaz cerceve olur (min kanal ~250); secili degilken ~10."""
    return selected_edge(frame, card) > 180


def card_face(frame: np.ndarray, card: Card) -> np.ndarray:
    x1, y1, x2, y2 = card.box(frame, FACE_BOX)
    return frame[y1:y2, x1:x2].astype(np.int16)


def face_diff(before: np.ndarray, frame: np.ndarray, card: Card) -> float:
    """Kart resminin `before`a gore ortalama renk farki."""
    after = card_face(frame, card)
    return float(np.abs(after - before).mean()) if before.shape == after.shape else 255.0


def card_changed(before: np.ndarray, frame: np.ndarray, card: Card, limit: float = None) -> bool:
    """Kart resmi `before`dan belirgin farkli mi (secim kalkti / kahraman birakildi)?"""
    return face_diff(before, frame, card) > (CARD_CHANGE if limit is None else limit)


# Haritanin dort kenari: ekran acisi araligi (derece; 0 = sag kose, 90 = alt kose, y asagi dogru).
SIDES: tuple[tuple[str, float, float], ...] = (
    ("sag ust", -90.0, 0.0),
    ("sag alt", 0.0, 90.0),
    ("sol alt", 90.0, 180.0),
    ("sol ust", 180.0, 270.0),
)


def polar(angle: float, r_px: float) -> NPoint:
    """Harita merkezinden aci (radyan) ve yaricapa (px) gore normalize nokta."""
    return ((MAP_CENTER[0] * REF[0] + math.cos(angle) * r_px) / REF[0],
            (MAP_CENTER[1] * REF[1] + math.sin(angle) * r_px) / REF[1])


def diamond_radius(angle: float, half_w: float = 430.0, half_h: float = 322.0) -> float:
    """Cizgi bulunamazsa kaba sinir: izometrik eskenar dortgen (genislik:yukseklik = 4:3)."""
    return 1.0 / (abs(math.cos(angle)) / half_w + abs(math.sin(angle)) / half_h)


def _ratio(p: NPoint) -> float:
    """Noktanin merkeze uzakliginin o yondeki kaba eskenar dortgen yaricapina orani."""
    dx, dy = p[0] * REF[0] - MAP_CENTER[0] * REF[0], p[1] * REF[1] - MAP_CENTER[1] * REF[1]
    return math.hypot(dx, dy) / diamond_radius(math.atan2(dy, dx))


@dataclass
class DeployReport:
    initial: int | None = None
    empty: bool = False
    taps: int = 0
    hits: int = 0                       # birlik biraktigi gorulen gruplardaki dokunuslar (ust sinir)
    misses: int = 0                     # hic birlik birakmayan dokunus grubu
    tail_rounds: int = 0                # paylar bittikten sonra (kart bosalmadi) tum kenarlarin disari kaydigi tur
    points: list[NPoint] = field(default_factory=list)      # tum dokunuslar (sirayla)
    missed: list[NPoint] = field(default_factory=list)      # hic birlik birakmayan gruplardaki dokunuslar
    sides: dict[str, int] = field(default_factory=dict)
    zone_coverage: float | None = None   # yanlis (us icindeki) cizgiler ayiklandiktan sonra
    zone_rejected: float = 0.0           # us icinde kaldigi icin cizgi sayilmayan yonlerin orani
    seconds: float = 0.0
    goblin_missing: bool = False         # cubukta (renkli) Sinsi Goblin karti bulunamadi
    heroes_found: list[str] = field(default_factory=list)
    heroes: list[str] = field(default_factory=list)          # birakilan kahramanlar
    heroes_failed: list[str] = field(default_factory=list)   # bulunan ama birakilamayan kahramanlar
    abilities: list[str] = field(default_factory=list)       # ozelligine dokunulan kahramanlar

    @property
    def deployed(self) -> int:
        """Kart bosaldiysa tamami; degilse birlik biraktigi gorulen dokunuslardan tahmin (ust sinir)."""
        if self.initial is None:
            return self.hits
        return self.initial if self.empty else min(self.initial, self.hits)


class GoblinDeployer:
    """Goblinleri haritanin dort kenarina, sinirin hemen disinda rastgele noktalara birakir.

    - Kenarlar rastgele sirayla gelir; her kenar toplamin dortte birini alir. Bir kenarin gorunen (arayuzle
      kapanmayan) yeri yoksa payi digerlerine gecer.
    - Her dokunusta kenar uzerinde rastgele bir aci secilir. Yaricap: kirmizi cizginin goruldugu acida cizgi
      +margin_px, gorulmeyende doldurulmus tahmin +blind_margin_px (cizgi hic yoksa kaba eskenar dortgen); ustune
      0..depth_px rastgele derinlik.
    - Kaba eskenar dortgenin min_line_ratio katindan icerde gorulen "cizgi" yok sayilir: us icindeki kirmizimsi
      surlar cizgi sanilabiliyor (2026-12-11: bos dokunuslarin cogu buydu).
    - Dokunuslar chunk buyuklugunde gruplar halinde, beklemeden yapilir. Her gruptan sonra kart sayacinin
      goruntusune bakilir: hic degismediyse o kenar yasak bolgeye dokunuyordur, step_out_px disari kayar ve
      baska bir kenarda birlik cikan derinlige (eskenar dortgen orani) atlar; birlik cikana kadar kucuk
      (probe_chunk, 3-5) gruplarla dokunur. Kart griye donunce biter.
    """

    def __init__(
        self,
        tap: Callable[[NPoint], None],
        grab: Callable[[float], np.ndarray],
        reader: DigitReader,
        bar: Callable[[np.ndarray], TroopBar],
        zone: DeployZone | None = None,
        settle_s: float | tuple[float, float] = (0.2, 0.35),
        default_count: int = 117,
        chunk: int | tuple[int, int] = (8, 12),
        margin_px: float = 12.0,
        blind_margin_px: float = 40.0,
        depth_px: float = 24.0,
        step_out_px: float = 30.0,
        max_side_misses: int = 5,
        hull_slack_px: float = 20.0,
        tap_gap_s: float | tuple[float, float] = (0.03, 0.06),
        min_zone_coverage: float = 0.2,
        min_line_ratio: float = 0.9,
        max_ratio: float = 1.5,
        blind_ratio: float = 1.22,
        probe_chunk: int | tuple[int, int] = (3, 5),
        tail_chunk: int | tuple[int, int] = (2, 4),
        select_wait_s: float | tuple[float, float] = (0.2, 0.3),
        select_poll_s: float | tuple[float, float] = (0.1, 0.15),
        hero_tries: int = 3,
        hero_settle_s: float | tuple[float, float] = (0.5, 0.8),
        hero_spread_px: float = 10.0,
        ability_delay_s: float | tuple[float, float] = (0.8, 1.4),
        card_spread_px: float = 10.0,
        tap_card: Callable[[NPoint], None] | None = None,
        tap_hero: Callable[[NPoint], None] | None = None,
        tap_card_named: Callable[[NPoint, Card], None] | None = None,
        snap: Callable[[str, np.ndarray], None] | None = None,
        rng: random.Random | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.zone_rejected = 0.0
        if zone is not None and zone.detected.any():
            kept = zone.restricted(lambda a: min_line_ratio * diamond_radius(a))
            self.zone_rejected = round(float((zone.detected & ~kept.detected).mean()), 2)
            if self.zone_rejected:
                logger.debug("cizgi: yonlerin %{:.0f}'i us icinde kaldigi icin yok sayildi (sur/sus)",
                            100 * self.zone_rejected)
            zone = kept
        self.zone = zone if zone is not None and zone.coverage >= min_zone_coverage else None
        self.probe_chunk = probe_chunk
        self.tail_chunk = tail_chunk
        self.select_wait_s = select_wait_s    # karta dokunduktan sonra ilk kareye kadar (en az; kisalmaz)
        self.select_poll_s = select_poll_s    # secim oturana kadar kareler arasi
        self.max_ratio = max_ratio
        self.blind_ratio = blind_ratio
        self.tap = tap
        self.tap_card = tap_card or tap   # birlik cubugundaki karta dokunus (konum kaymasi burada eklenir)
        self.tap_hero = tap_hero or tap   # kahramani sahaya birakma dokunusu
        self.tap_card_named = tap_card_named   # verilirse karta dokunus bununla: (nokta, kart) -> hesap verileri
        self.card_spread_px = card_spread_px
        self.grab = grab          # grab(after_ts) -> bu andan sonra uretilmis kare
        self.reader = reader
        self.bar = bar            # bar(kare) -> cubuktaki kartlar (sablonla)
        self.card: Card | None = None
        self.hero_tries = hero_tries
        self.hero_settle_s = hero_settle_s
        self.hero_spread_px = hero_spread_px
        self.snap = snap          # snap(ad, kare): teshis icin kare kaydi (istege bagli)
        self.ability_delay_s = ability_delay_s
        self.settle_s = settle_s
        self.default_count = default_count
        self.chunk = chunk
        self.margin_px = margin_px
        self.blind_margin_px = blind_margin_px
        self.depth_px = depth_px
        self.step_out_px = step_out_px
        self.max_side_misses = max_side_misses
        self.hull_slack_px = hull_slack_px
        self.tap_gap_s = tap_gap_s
        self.rng = rng or random.Random()
        self.clock = clock
        self.sleep = sleep
        self._seen: dict[int, bool] = {}    # kenar -> yalnizca cizginin goruldugu acilar mi kullanilacak
        self._hull = self._line_hull()

    def _frame(self) -> np.ndarray:
        return self.grab(self.clock())

    def _pick(self, v: float | tuple[float, float]) -> float:
        """Sure: aralik verildiyse her seferinde rastgele."""
        return self.rng.uniform(*v) if isinstance(v, tuple) else float(v)

    def _pick_int(self, v: int | tuple[int, int]) -> int:
        return self.rng.randint(*v) if isinstance(v, tuple) else int(v)

    def _press_card(self, card: Card) -> None:
        """Karta, ortasinin +-card_spread_px cevresinde rastgele bir noktadan dokunur."""
        r = self.card_spread_px
        p = ((card.x + self.rng.uniform(-r, r)) / REF[0], (card.y + self.rng.uniform(-r, r)) / REF[1])
        if self.tap_card_named is not None:
            self.tap_card_named(p, card)
        else:
            self.tap_card(p)

    def _select_slot(self, max_wait_s: float = 1.2) -> np.ndarray:
        """Karti secer ve kalkma animasyonu bitene kadar bekler.

        Secili kart birkac kare boyunca yukari kayar; taban imza animasyon ortasinda alinirsa sayac "degisti"
        gorunur. Iki ardisik karede imza ayni ve kart secili gorunene kadar beklenir.
        """
        self._press_card(self.card)
        self.sleep(self._pick(self.select_wait_s))
        frame = self._frame()
        sig = count_signature(frame, self.card)
        t_end = self.clock() + max_wait_s
        while self.clock() < t_end:
            self.sleep(self._pick(self.select_poll_s))
            nxt = self._frame()
            nsig = count_signature(nxt, self.card)
            if int((nsig ^ sig).sum()) < CHANGE_PIXELS // 2 and slot_selected(nxt, self.card):
                return nxt
            frame, sig = nxt, nsig
        logger.warning("kart secimi {:.1f} sn icinde oturmadi; son kare taban alindi", max_wait_s)
        return frame

    def _radius(self, angle: float) -> float:
        blind = max(diamond_radius(angle) + self.blind_margin_px, self.blind_ratio * diamond_radius(angle))
        if self.zone is None:
            return blind
        if self.zone.detected_at(angle):
            return self.zone.radius_at(angle) + self.margin_px
        # Gorulmeyen aci: doldurulmus tahmin kosede ve az cizgide sinirin icinde kalabiliyor; kaba eskenar dortgenden
        # icerde olmasin. Fazla disari birakmak (goblin biraz yurur), icerde kalmaktan (dokunus bosa gider) ucuz.
        # Cizgi gorulmeyen yonde gercek sinir 2026-12-11'de eskenar dortgenin 1.10-1.24 katindaydi (bos dokunus
        # koordinatlari); blind_ratio bunun disinda baslatir.
        return max(self.zone.radius_at(angle) + self.blind_margin_px, blind)

    def _line_hull(self) -> np.ndarray | None:
        """Gorulen cizgi noktalarinin dis zarfi (px). Us iceride kirmizimsi bir sey cizgi sanilirsa o acinin
        yaricapi kucuk cikar; zarfin belirgin icinde kalan aday nokta bu yuzden reddedilir."""
        if self.zone is None or not self.zone.detected.any():
            return None
        cx, cy = MAP_CENTER[0] * REF[0], MAP_CENTER[1] * REF[1]
        a = self.zone.angles[self.zone.detected]
        r = self.zone.radii[self.zone.detected]
        pts = np.stack([cx + np.cos(a) * r, cy + np.sin(a) * r], axis=1).astype(np.float32)
        return cv2.convexHull(pts) if len(pts) >= 3 else None

    def _inside_line(self, p: NPoint) -> bool:
        """Nokta gorulen cizgilerin dis zarfinin hull_slack_px'ten fazla icinde mi?"""
        if self._hull is None:
            return False
        d = cv2.pointPolygonTest(self._hull, (p[0] * REF[0], p[1] * REF[1]), True)
        return d > self.hull_slack_px

    def _seen_fraction(self, side: int) -> float:
        """Kenarin aci araliginda cizginin goruldugu (ve dokunulabilir) yonlerin orani."""
        if self.zone is None:
            return 0.0
        _, lo, hi = SIDES[side]
        angles = [math.radians(lo + (hi - lo) * (i + 0.5) / 45) for i in range(45)]
        seen = [a for a in angles if self.zone.detected_at(a) and tappable(polar(a, self._radius(a)))]
        return len(seen) / len(angles)

    def _random_point(self, side: int, extra: float, floor: float = 0.0) -> NPoint | None:
        """Kenar uzerinde rastgele, dokunulabilir bir nokta (arayuze denk gelirse yeniden cekilir).

        Kenarda cizgi yeterince goruluyorsa yalnizca goruldugu acilar kullanilir: gorulmeyen acidaki tahmin
        koselerde (iki kenar arasi doldurma) sinirin icinde kalabiliyordu."""
        _, lo, hi = SIDES[side]
        if side not in self._seen:
            self._seen[side] = self._seen_fraction(side) >= 0.1
        need_seen = self._seen[side]
        for _ in range(80):
            a = math.radians(self.rng.uniform(lo, hi))
            if need_seen and not self.zone.detected_at(a):
                continue
            # Harita kenari: eskenar dortgenin ~1.5 kati otesi oyun alani degil (2026-12-11: ek turlar kenarlari
            # haritanin disina itti, oradaki dokunuslar bos gitti).
            r = max(self._radius(a) + extra, floor * diamond_radius(a)) + self.rng.uniform(0.0, self.depth_px)
            p = polar(a, min(r, self.max_ratio * diamond_radius(a)))
            if tappable(p) and not self._inside_line(p):
                return p
        return None

    def deploy(self) -> DeployReport:
        t0 = self.clock()
        rep = DeployReport()
        # Sayi kart SECILMEDEN okunur: secili kart birkac piksel yukari kalkar ve rakamlarin ustu kesilir.
        frame = self._frame()
        bar = self.bar(frame)
        rep.heroes_found = [h.label for h in bar.heroes]
        if bar.goblin is None or slot_empty(frame, bar.goblin):
            logger.error("birlik çubuğunda Sinsi Goblin kartı bulunamadı (ya da kart boş); konuşlandırma yapılmıyor")
            rep.goblin_missing = True
            return rep
        self.card = bar.goblin
        logger.debug("goblin kartı x={:.0f} (skor {:.2f}); kahramanlar: {}", self.card.x, self.card.score,
                     ", ".join(f"{h.label} x={h.x:.0f}" for h in bar.heroes) or "yok")
        r = self.reader.read(frame, count_roi(frame, self.card), "white")
        # Tek haneli okuma supheli (kirpilmis sayi): bilinmiyor say.
        rep.initial = r.value if r.ok and r.confidence >= 0.7 and len(r.text) >= 2 else None
        total = rep.initial or self.default_count
        rep.zone_coverage = round(self.zone.coverage, 2) if self.zone is not None else None
        rep.zone_rejected = self.zone_rejected
        live = [k for k in range(len(SIDES)) if self._random_point(k, 0.0) is not None]
        if not live:
            logger.warning("dokunulabilir kenar yok; konuslandirma yapilmiyor")
            return rep
        frame = self._select_slot()
        sig = count_signature(frame, self.card)
        quota = {k: total // len(live) + (1 if i < total % len(live) else 0) for i, k in enumerate(live)}
        extra = {k: 0.0 for k in live}
        misses = {k: 0 for k in live}
        floor = {k: 0.0 for k in live}          # eskenar dortgen orani: bu kenar en az bu derinlikten birakir
        probing = {k: False for k in live}      # bos gruptan sonra birlik cikana kadar kucuk gruplar
        hit_ratios: list[float] = []            # birlik cikan gruplarin derinligi (eskenar dortgen orani)
        logger.debug("{} goblin{}, {} kenar: {}", total, "" if rep.initial else " (varsayilan)", len(live),
                     ", ".join(SIDES[k][0] for k in live))

        budget = 2 * total
        while live and not rep.empty and rep.taps < budget:
            order = list(live)
            self.rng.shuffle(order)
            spent = all(q <= 0 for q in quota.values())
            if spent:
                # Paylar bitti ama kart bosalmadi: bazi gruplarin bir kismi yasak bolgeye dustu (yalnizca HIC birlik
                # cikmayan grup fark edilebiliyor). Hangi kenar oldugu bilinmez: hepsi disari kayar.
                rep.tail_rounds += 1
                for k in live:
                    extra[k] += self.step_out_px
            for k in order:
                if rep.empty or rep.taps >= budget:
                    break
                # Paylar bitince kalan sayisi bilinmez: kart bosaldiktan sonra fazladan dokunmamak icin kucuk gruplar.
                if spent:
                    n = self._pick_int(self.tail_chunk)
                else:
                    n = min(self._pick_int(self.probe_chunk if probing[k] else self.chunk), quota[k])
                if n <= 0:
                    continue
                pts = [p for p in (self._random_point(k, extra[k], floor[k]) for _ in range(n)) if p is not None]
                for p in pts:
                    self.tap(p)
                    self.sleep(self._pick(self.tap_gap_s))
                name = SIDES[k][0]
                rep.taps += len(pts)
                rep.points.extend(pts)
                rep.sides[name] = rep.sides.get(name, 0) + len(pts)
                quota[k] -= len(pts)
                self.sleep(self._pick(self.settle_s))
                frame = self._frame()
                new = count_signature(frame, self.card)
                rep.empty = slot_empty(frame, self.card)
                if pts and (rep.empty or int((new ^ sig).sum()) >= CHANGE_PIXELS):
                    rep.hits += len(pts)
                    hit_ratios.append(float(np.median([_ratio(p) for p in pts])))
                    probing[k] = False
                    if misses[k]:
                        # Disari kayarak ilk kez birlik cikti: sinir bu derinlik araligindadir, grubun bir kismi
                        # hala icerde olabilir. Bir derinlik payi daha disari (bundan sonraki dokunuslar tam disarida).
                        extra[k] += self.depth_px
                    misses[k] = 0
                else:
                    # Hic birlik cikmadi: bu kenarda yasak bolgeye dokunuluyor; disari kay, payi geri al.
                    rep.misses += 1
                    rep.missed.extend(pts)
                    misses[k] += 1
                    extra[k] += self.step_out_px
                    probing[k] = True
                    if hit_ratios:
                        # Baska kenarlarda birlik cikan derinlik: us kabaca simetrik, oraya atla.
                        floor[k] = max(floor[k], float(np.median(hit_ratios)))
                    quota[k] += len(pts)
                    if misses[k] >= self.max_side_misses or not pts:
                        live.remove(k)
                        logger.warning("kenar {}: birlik birakilamadi, birakiliyor", name)
                        for j in live:
                            quota[j] += max(quota[k], 0) // len(live)
                        quota[k] = 0
                sig = new
        logger.info("goblinler bırakıldı: {} goblin, 4 kenara {} dokunuş, {:.1f} sn{}",
                    rep.deployed, rep.taps, self.clock() - t0, "" if rep.empty else " (kart boşalmadı)")
        logger.debug("kenarlar: {}; {} bos grup, {} ek tur", ", ".join(f"{k} {v}" for k, v in rep.sides.items()),
                     rep.misses, rep.tail_rounds)
        if rep.hits:
            self._deploy_heroes(rep, bar.heroes)
        rep.seconds = self.clock() - t0
        return rep

    def _hero_anchor(self, good: list[NPoint]) -> NPoint | None:
        """Kahramanlarin birakilacagi yer: goblinlerin cikabildigi noktalardan biri; yoksa herhangi bir kenarda."""
        if good:
            return self.rng.choice(good)
        sides = list(range(len(SIDES)))
        self.rng.shuffle(sides)
        return next((p for p in (self._random_point(k, 0.0) for k in sides) if p is not None), None)

    def _near(self, anchor: NPoint) -> NPoint:
        """Yerin +-hero_spread_px cevresinde rastgele, dokunulabilir bir nokta (bulunamazsa yerin kendisi)."""
        for _ in range(20):
            p = (anchor[0] + self.rng.uniform(-self.hero_spread_px, self.hero_spread_px) / REF[0],
                 anchor[1] + self.rng.uniform(-self.hero_spread_px, self.hero_spread_px) / REF[1])
            if tappable(p):
                return p
        return anchor

    def _select_card(self, card: Card, max_wait_s: float = 1.2) -> np.ndarray | None:
        """Karta dokunur; kart secili gorunene ve resmi iki karede ayni kalana kadar bekler (kalkma animasyonu)."""
        if self.snap:
            self.snap(f"{card.label}-0once", self._frame())
        self._press_card(card)
        self.sleep(self._pick(self.select_wait_s))
        prev = self._frame()
        t_end = self.clock() + max_wait_s
        i = 0
        while self.clock() < t_end:
            self.sleep(self._pick(self.select_poll_s))
            frame = self._frame()
            i += 1
            sel, still = slot_selected(frame, card), face_diff(card_face(prev, card), frame, card)
            logger.debug("kahraman {} secim karesi {}: cerceve {:.0f}, secili {}, kart farki {:.1f}", card.label, i,
                         selected_edge(frame, card), sel, still)
            if self.snap and i <= 6:
                self.snap(f"{card.label}-secim{i}", frame)
            if sel and still < CARD_STILL:
                return frame
            prev = frame
        return None

    def _deploy_heroes(self, rep: DeployReport, heroes: list[Card]) -> None:
        """Bulunan kahramanlari ayni yere (+-10 px) birakir, sonra her birinin kartina bir kez dokunup ozelligini
        kullanir. Birakildigi, secimin kalkmasi ve kart resminin degismesinden anlasilir."""
        if not heroes:
            return
        missed = set(rep.missed)
        good = [p for p in rep.points if p not in missed]
        anchor = self._hero_anchor(good)
        deployed: list[Card] = []
        for card in heroes:
            selected = self._select_card(card)
            if selected is None:
                rep.heroes_failed.append(card.label)
                logger.warning("kahraman kartı seçilemedi: {}", card.label)
                continue
            if self.snap:
                self.snap(f"{card.label}-secili", selected)
            base = card_face(selected, card)
            ok = False
            for attempt in range(self.hero_tries):
                if anchor is None:
                    break
                p = self._near(anchor)
                self.tap_hero(p)
                rep.points.append(p)
                self.sleep(self._pick(self.hero_settle_s))
                frame = self._frame()
                diff = face_diff(base, frame, card)
                still_selected = slot_selected(frame, card)
                if self.snap:
                    self.snap(f"{card.label}-birakma{attempt + 1}", frame)
                logger.debug("kahraman {}: deneme {}, kart farki {:.1f}, hala secili: {}", card.label, attempt + 1,
                             diff, still_selected)
                if diff > CARD_CHANGE and not still_selected:
                    ok = True
                    break
                # Bu yer tutmadi (yasak bolge): yeni rastgele bir yer; sonraki kahramanlar da oraya.
                if anchor in good and len(good) > 1:
                    good.remove(anchor)
                anchor = self._hero_anchor(good)
            if ok:
                deployed.append(card)
                rep.heroes.append(card.label)
            else:
                rep.heroes_failed.append(card.label)
                logger.warning("kahraman bırakılamadı: {} ({} deneme)", card.label, self.hero_tries)
        if not deployed:
            return
        self.sleep(self._pick(self.ability_delay_s))
        for card in deployed:
            self._press_card(card)                  # birakilmis kahramanin kartina dokunmak ozelligini kullanir
            rep.abilities.append(card.label)
            self.sleep(self.rng.uniform(0.1, 0.3))
        logger.info("kahramanlar bırakıldı ve özellikleri kullanıldı: {}", ", ".join(rep.heroes))
