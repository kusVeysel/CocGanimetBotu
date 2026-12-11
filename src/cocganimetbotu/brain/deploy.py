"""Sinsi Goblin konuslandirma: haritanin dort kenarina, kirmizi sinirin hemen disinda rastgele noktalara.

  - Kenarlar ve kenar uzerindeki noktalar her saldirida rastgele; her kenar goblinlerin dortte birini alir.
  - Sinir, kesif karesindeki ince kirmizi cizgiden (DeployZone) okunur; cizgi gorulmeyen acida tahmin + pay.
  - Yasak bolgeye dokunmak birlik birakmaz; birakilip birakilmadigi birlik kartindaki sayacin (x117)
    GORUNTUSUNUN degismesinden anlasilir (kucuk rakamlari okumak guvenilir degil). Bir kenarda hic birlik
    cikmazsa o kenar disari kayar.
  - Kart griye donunce tum birlikler birakilmistir.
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

# Birlik cubugundaki kartlar: 0. kart Sinsi Goblin.
_SLOT_X = (132, 239, 346, 443, 540, 637, 744, 841, 948)
SLOT_CENTERS: tuple[NPoint, ...] = tuple((x / REF[0], 652 / REF[1]) for x in _SLOT_X)
SLOT_COUNT_ROIS: tuple[Rect, ...] = tuple(_r(x - 14, 596, x + 45, 621) for x in _SLOT_X)
SLOT_CARD_ROIS: tuple[Rect, ...] = tuple(_r(x - 30, 622, x + 30, 680) for x in _SLOT_X)

# Kesif kamerasinda koy haritasinin merkezi.
MAP_CENTER: NPoint = (640 / REF[0], 318 / REF[1])
CHANGE_PIXELS = 12      # sayac maskesinde bu kadar piksel degisirse birlik birakilmistir
EMPTY_SATURATION = 18   # bos (gri) kartin ortalama doygunlugu bunun altinda


def tappable(p: NPoint) -> bool:
    x, y = p
    if not (SCREEN_MARGIN <= x <= 1 - SCREEN_MARGIN and SCREEN_MARGIN <= y <= 1 - SCREEN_MARGIN):
        return False
    return not any(z.contains(p) for z in NO_TAP_ZONES)


def count_signature(frame: np.ndarray, slot: int) -> np.ndarray:
    x1, y1, x2, y2 = SLOT_COUNT_ROIS[slot].to_px((frame.shape[1], frame.shape[0]))
    return text_mask(frame[y1:y2, x1:x2], "white") > 0


def slot_empty(frame: np.ndarray, slot: int) -> bool:
    """Bos kart gri tonludur (doygunluk ~0); dolu kart ~110."""
    x1, y1, x2, y2 = SLOT_CARD_ROIS[slot].to_px((frame.shape[1], frame.shape[0]))
    card = frame[y1:y2, x1:x2].astype(np.int16)
    return bool((card.max(axis=2) - card.min(axis=2)).mean() < EMPTY_SATURATION)


def slot_selected(frame: np.ndarray, slot: int) -> bool:
    """Secili kartin sol kenari beyaz cerceve olur (min kanal ~250); secili degilken ~10."""
    h, w = frame.shape[:2]
    x = int((_SLOT_X[slot] - 48) * w / REF[0])
    col = frame[int(610 * h / REF[1]):int(700 * h / REF[1]), x].astype(np.int16)
    return bool(col.min(axis=1).mean() > 180)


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
      (probe_chunk) gruplarla dokunur. Kart griye donunce biter.
    """

    def __init__(
        self,
        tap: Callable[[NPoint], None],
        grab: Callable[[float], np.ndarray],
        reader: DigitReader,
        zone: DeployZone | None = None,
        slot: int = 0,
        settle_s: float = 0.16,
        default_count: int = 117,
        chunk: int = 10,
        margin_px: float = 12.0,
        blind_margin_px: float = 40.0,
        depth_px: float = 24.0,
        step_out_px: float = 30.0,
        max_side_misses: int = 5,
        hull_slack_px: float = 20.0,
        tap_gap_s: float = 0.015,
        min_zone_coverage: float = 0.2,
        min_line_ratio: float = 0.9,
        max_ratio: float = 1.5,
        blind_ratio: float = 1.22,
        probe_chunk: int = 4,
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
        self.max_ratio = max_ratio
        self.blind_ratio = blind_ratio
        self.tap = tap
        self.grab = grab          # grab(after_ts) -> bu andan sonra uretilmis kare
        self.reader = reader
        self.slot = slot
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

    def _select_slot(self, max_wait_s: float = 1.2) -> np.ndarray:
        """Karti secer ve kalkma animasyonu bitene kadar bekler.

        Secili kart birkac kare boyunca yukari kayar; taban imza animasyon ortasinda alinirsa sayac "degisti"
        gorunur. Iki ardisik karede imza ayni ve kart secili gorunene kadar beklenir.
        """
        self.tap(SLOT_CENTERS[self.slot])
        self.sleep(0.2)
        frame = self._frame()
        sig = count_signature(frame, self.slot)
        t_end = self.clock() + max_wait_s
        while self.clock() < t_end:
            self.sleep(0.1)
            nxt = self._frame()
            nsig = count_signature(nxt, self.slot)
            if int((nsig ^ sig).sum()) < CHANGE_PIXELS // 2 and slot_selected(nxt, self.slot):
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
        if slot_empty(frame, self.slot):
            logger.warning("birlik karti bos; konuslandirma yapilmiyor")
            rep.empty = True
            return rep
        r = self.reader.read(frame, SLOT_COUNT_ROIS[self.slot], "white")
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
        sig = count_signature(frame, self.slot)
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
                # Paylar bitince kalan sayisi bilinmez: kart bosaldiktan sonra fazladan dokunmamak icin ucer ucer.
                n = 3 if spent else min(self.probe_chunk if probing[k] else self.chunk, quota[k])
                if n <= 0:
                    continue
                pts = [p for p in (self._random_point(k, extra[k], floor[k]) for _ in range(n)) if p is not None]
                for p in pts:
                    self.tap(p)
                    self.sleep(self.tap_gap_s)
                name = SIDES[k][0]
                rep.taps += len(pts)
                rep.points.extend(pts)
                rep.sides[name] = rep.sides.get(name, 0) + len(pts)
                quota[k] -= len(pts)
                self.sleep(self.settle_s)
                frame = self._frame()
                new = count_signature(frame, self.slot)
                rep.empty = slot_empty(frame, self.slot)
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
        rep.seconds = self.clock() - t0
        logger.info("goblinler bırakıldı: {} goblin, 4 kenara {} dokunuş, {:.1f} sn{}",
                    rep.deployed, rep.taps, rep.seconds, "" if rep.empty else " (kart boşalmadı)")
        logger.debug("kenarlar: {}; {} bos grup, {} ek tur", ", ".join(f"{k} {v}" for k, v in rep.sides.items()),
                     rep.misses, rep.tail_rounds)
        return rep
