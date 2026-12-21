"""Savas/kesif ekranindaki birlik cubugu: Sinsi Goblin ve kahraman kartlarini sablonla bulur.

Kart sirasi ve konumu hesaba gore degisir (kusatma makinesi, kahraman sayisi, buyuler); bu yuzden hicbir kart
konumu sabit degildir. Her kartin yuzunden kesilmis bir sablon (`troop.sneaky_goblin`, `hero.*`) cubukta aranir;
kartin merkezi, sayaci ve secili cercevesi bulunan sablona gore hesaplanir.

  - Sablon kartin YUZUNDEN alinir: seviye rozeti (sol alt), ekipman simgesi (sol ust), sayac (ust) ve yukseltme
    rozeti hesaba/ekipmana gore degistigi icin disarida kalir.
  - Secili kart ~%8 buyur ve birkac piksel kalkar: her sablon iki olcekte aranir.
  - Bos (gri) kart bulunmus sayilmaz: goblinler bitmistir.
  - Yeni bir kahraman (ya da kostum) icin `hero.<ad>` adiyla sablon eklemek yeter (`cocganimetbotu template`).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from cocganimetbotu.geometry import NPoint
from cocganimetbotu.perception.templates import TemplateMatcher

REF = (1280, 720)
GOBLIN = "troop.sneaky_goblin"
HERO_PREFIX = "hero."
CARD_SCALES = (1.0, 1.08)              # normal ve secili kart
# Kartlar cubugun her yerinde olabilir: kayitli arama bolgesi (sablon kesilirken dar kaydedilir) yok sayilir,
# ekranin alt beste biri (birlik cubugu) taranir.
BAR_ROI = (0.0, 0.8, 1.0, 1.0)
# Kartin merkezi, sablonun merkezine gore (px, 1280x720, olcek 1): sablon kartin yuzunden saga kayik kesildi.
CARD_OFFSET = (-10.0, 0.0)
# Kart geometrisi, kart merkezine gore (px, 1280x720).
COUNT_BOX = (-14, -56, 45, -31)        # "x117" sayaci
FACE_BOX = (-30, -30, 30, 28)          # kart resmi (bos/gri kontrolu, degisim kontrolu)
SELECT_EDGE_X = (42, 53)               # secili kartin ince beyaz cercevesi: sol ve sag kenar bu uzaklikta (2-3 px)
SELECT_EDGE_Y = (-42, 48)
EMPTY_SATURATION = 18                  # bos (gri) kartin ortalama doygunlugu bunun altinda; dolu kart ~110
SAME_CARD_PX = 40                      # iki sablon bu kadar yakinda eslesirse ayni karttir


@dataclass(frozen=True)
class Card:
    name: str              # troop.sneaky_goblin, hero.grand_warden ...
    x: float               # kart merkezi (px, 1280x720)
    y: float
    score: float
    scale: float = 1.0

    @property
    def label(self) -> str:
        return self.name.split(".", 1)[-1].replace("_", " ")

    @property
    def center(self) -> NPoint:
        return (self.x / REF[0], self.y / REF[1])

    def box(self, frame: np.ndarray, rel: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """Karta gore verilen kutunun karedeki piksel sinirlari (kare boyutuna olceklenmis)."""
        h, w = frame.shape[:2]
        fx, fy = w / REF[0], h / REF[1]
        x1, y1, x2, y2 = rel
        return (max(0, int((self.x + x1) * fx)), max(0, int((self.y + y1) * fy)),
                min(w, int((self.x + x2) * fx)), min(h, int((self.y + y2) * fy)))



@dataclass
class TroopBar:
    goblin: Card | None = None
    heroes: list[Card] = field(default_factory=list)   # soldan saga


def _best(matcher: TemplateMatcher, frame: np.ndarray, name: str) -> Card | None:
    entry = matcher.entry(name)
    tpl = matcher._template(name)
    best = None
    for s in CARD_SCALES:
        t = tpl if s == 1.0 else cv2.resize(tpl, None, fx=s, fy=s, interpolation=cv2.INTER_LINEAR)
        m = matcher.score_image(frame, t, BAR_ROI, entry.threshold, name)
        if m.ok and (best is None or m.score > best[0].score):
            best = (m, s)
    if best is None:
        return None
    m, s = best
    cx, cy = m.center
    return Card(name, cx * REF[0] + CARD_OFFSET[0] * s, cy * REF[1] + CARD_OFFSET[1] * s, round(m.score, 3), s)


def card_empty(frame: np.ndarray, card: Card) -> bool:
    """Bos kart gri tonludur (doygunluk ~0)."""
    x1, y1, x2, y2 = card.box(frame, FACE_BOX)
    face = frame[y1:y2, x1:x2].astype(np.int16)
    return bool(face.size == 0 or (face.max(axis=2) - face.min(axis=2)).mean() < EMPTY_SATURATION)


def read_bar(matcher: TemplateMatcher, frame: np.ndarray) -> TroopBar:
    """Cubuktaki Sinsi Goblin ve kahraman kartlari. Gri (bos) goblin karti bulunmamis sayilir."""
    bar = TroopBar()
    goblin = _best(matcher, frame, GOBLIN)
    if goblin is not None and not card_empty(frame, goblin):
        bar.goblin = goblin
    heroes: list[Card] = []
    for name in matcher.names():
        if not name.startswith(HERO_PREFIX):
            continue
        card = _best(matcher, frame, name)
        if card is None or (goblin is not None and abs(card.x - goblin.x) < SAME_CARD_PX):
            continue
        same = [h for h in heroes if abs(h.x - card.x) < SAME_CARD_PX]
        if same and same[0].score >= card.score:
            continue
        heroes = [h for h in heroes if h not in same] + [card]
    bar.heroes = sorted(heroes, key=lambda c: c.x)
    return bar
