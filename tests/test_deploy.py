"""Goblin konuslandirma: kart durumu (gercek goruntu) ve dort kenara rastgele birakma (sahte harita)."""

import math
import random
from pathlib import Path

import numpy as np
import pytest

from cocganimetbotu.brain import deploy as D
from cocganimetbotu.config import PROJECT_ROOT
from cocganimetbotu.imageio import imread
from cocganimetbotu.perception.templates import TemplateMatcher
from cocganimetbotu.perception.troop_bar import Card, TroopBar, read_bar

F = Path(__file__).parent / "fixtures" / "screens"
GOB = Card("troop.sneaky_goblin", 132, 652, 1.0)      # test goruntulerinde goblin kartinin bulundugu yer


def BAR(frame):
    return TroopBar(GOB, [])


@pytest.fixture(scope="module")
def matcher():
    return TemplateMatcher.load(PROJECT_ROOT / "data/ui_registry.yaml", PROJECT_ROOT, (1280, 720))


def test_troop_bar_found_by_template_on_real_frames(matcher):
    heroes = ["minion prince", "dragon duke", "grand warden", "royal champion"]
    for name in ("scouting/scout_22s.jpg", "scouting/scout_piggy.jpg", "battle/battle_goblin_selected.jpg",
                 "battle/battle_start.jpg", "battle/battle_surrender.jpg"):
        bar = read_bar(matcher, imread(F / name))
        assert bar.goblin is not None and abs(bar.goblin.x - 132) <= 3 and abs(bar.goblin.y - 652) <= 4, name
        assert [h.label for h in bar.heroes] == heroes, name
    assert read_bar(matcher, imread(F / "scouting/scout_piggy.jpg")).goblin.scale > 1     # secili kart (buyuk)


def test_selected_hero_card_has_thin_border(matcher):
    """Canli kareler (yalnizca birlik cubugu, gerisi siyah): secili kahraman kartinin cercevesi ince (2-3 px);
    tek sutuna bakan eski olcum iskaliyordu (2026-12-22: hicbir kahraman secili gorulmedi)."""
    plain = imread(F / "battle/bar_heroes_unselected.png")
    bar = read_bar(matcher, plain)
    assert [h.label for h in bar.heroes] == ["minion prince", "grand warden", "dragon duke", "royal champion"]
    assert not any(D.slot_selected(plain, h) for h in bar.heroes)
    for shot, k in (("bar_hero1_selected.png", 0), ("bar_hero3_selected.png", 2)):
        frame = imread(F / "battle" / shot)
        assert [D.slot_selected(frame, h) for h in bar.heroes] == [i == k for i in range(4)], shot
        assert D.card_changed(D.card_face(plain, bar.heroes[k]), frame, bar.heroes[k])


def test_empty_goblin_card_counts_as_missing(matcher):
    bar = read_bar(matcher, imread(F / "battle/battle_slot_empty.jpg"))
    assert bar.goblin is None and len(bar.heroes) == 4


def test_no_troop_bar_on_other_screens(matcher):
    for f in sorted((F / "home").glob("*.jpg"))[:5] + sorted((F / "army_attack").glob("*.jpg")):
        bar = read_bar(matcher, imread(f))
        assert bar.goblin is None and bar.heroes == [], f.name


def test_card_moved_along_bar_is_still_found(matcher):
    """Kart sirasi hesaba gore degisir: goblin karti cubukta baska yere kaysa da bulunur."""
    img = imread(F / "scouting/scout_22s.jpg").copy()
    card = img[592:712, 86:178].copy()
    img[592:712, 86:178] = img[592:712, 980:1072]            # eski yer bos
    img[592:712, 980:1072] = card                            # goblin sona tasindi
    bar = read_bar(matcher, img)
    assert bar.goblin is not None and abs(bar.goblin.x - 1026) <= 3


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.now += dt


def test_slot_empty_on_real_frames():
    assert D.slot_empty(imread(F / "battle/battle_slot_empty.jpg"), GOB)
    for name in ("battle/battle_start.jpg", "battle/battle_surrender.jpg", "scouting/scout_dead_base.jpg"):
        assert not D.slot_empty(imread(F / name), GOB), name


def test_count_signature_changes_with_count():
    # Hepsi secili kart (beyaz cerceve); konuslandirici imzayi karti sectikten sonra alir.
    sel117 = D.count_signature(imread(F / "battle/battle_goblin_selected.jpg"), GOB)
    sel99a = D.count_signature(imread(F / "battle/battle_deploying.jpg"), GOB)
    sel99b = D.count_signature(imread(F / "battle/battle_surrender.jpg"), GOB)
    assert int((sel99a ^ sel99b).sum()) < D.CHANGE_PIXELS
    assert int((sel117 ^ sel99a).sum()) >= D.CHANGE_PIXELS


def test_slot_selected_on_real_frames():
    assert D.slot_selected(imread(F / "battle/battle_goblin_selected.jpg"), GOB)
    assert D.slot_selected(imread(F / "battle/battle_surrender.jpg"), GOB)
    for name in ("battle/battle_start.jpg", "scouting/scout_dead_base.jpg", "scouting/scout_pale_1.jpg"):
        assert not D.slot_selected(imread(F / name), GOB), name


def r_of(p) -> float:
    return math.hypot((p[0] - D.MAP_CENTER[0]) * D.REF[0], (p[1] - D.MAP_CENTER[1]) * D.REF[1])


def on_card(p, card, px: float = 10.5) -> bool:
    """Karta dokunus: kart ortasinin +-10 px cevresinde (dokunus rastgele kayar)."""
    return abs(p[0] * D.REF[0] - card.x) <= px and abs(p[1] * D.REF[1] - card.y) <= px


def deg_of(p) -> float:
    return math.degrees(math.atan2((p[1] - D.MAP_CENTER[1]) * D.REF[1], (p[0] - D.MAP_CENTER[0]) * D.REF[0]))


class FakeMap:
    """Merkezden `radius` pikselden uzaktaki dokunuslar birlik birakir; kart durumunu taklit eder."""

    def __init__(self, total: int, radius: float, anim: int = 0) -> None:
        self.anim = anim          # kart secilince bu kadar kare boyunca "kalkma animasyonu" (imza farkli)
        self.anim_left = 0
        self.remaining = total
        self.radius = radius
        self.taps: list = []
        self.drops: list = []

    def tap(self, p):
        self.taps.append(p)
        if on_card(p, GOB):
            self.anim_left = self.anim
            return
        if r_of(p) >= self.radius and self.remaining > 0:
            self.remaining -= 1
            self.drops.append(p)

    def grab(self, t):
        f = np.full((720, 1280, 3), self.remaining, np.uint8)  # kare = sayac durumu
        f[0, 0, 1] = self.anim_left                            # + animasyon evresi
        self.anim_left = max(0, self.anim_left - 1)
        return f


@pytest.fixture
def fake_imaging(monkeypatch):
    """Goruntu fonksiyonlarini sahte haritanin durumuna bagla (gorsel kisim ayrica test ediliyor)."""
    # her sayac degeri icin farkli rastgele desen (gercekte rakam degisince ~40 piksel degisir)
    monkeypatch.setattr(D, "count_signature",
                        lambda f, s: np.random.default_rng(int(f[0, 0, 0]) * 1000 + int(f[0, 0, 1])).random(256) > 0.5)
    monkeypatch.setattr(D, "slot_selected", lambda f, s: True)
    monkeypatch.setattr(D, "slot_empty", lambda f, s: int(f[0, 0, 0]) == 0)


class Reader:
    def __init__(self, value):
        self.value = value

    def read(self, frame, roi, color):
        from cocganimetbotu.perception.digits import Reading
        return Reading(self.value, str(self.value or ""), 0.9 if self.value else 0.0)


def ring_zone(radius: float, detected=None):
    from cocganimetbotu.perception.deploy_zone import DeployZone

    n = 180
    det = np.ones(n, bool) if detected is None else detected
    return DeployZone(np.linspace(0, 2 * math.pi, n, endpoint=False), np.full(n, float(radius)), det, [])


def deployer(m, clock, reader=108, seed=1, **kw):
    # Halka bicimli sentetik sinir (300 px) yatayda kaba eskenar dortgenin icinde kalir; us ici cizgi filtresi
    # ayrica test ediliyor.
    kw.setdefault("min_line_ratio", 0.0)
    return D.GoblinDeployer(m.tap, m.grab, Reader(reader), kw.pop("bar", BAR), clock=clock, sleep=clock.sleep,
                            rng=random.Random(seed), **kw)


def test_drops_on_all_four_sides_just_outside_the_line(fake_imaging):
    clock, m = Clock(), FakeMap(total=108, radius=300)
    rep = deployer(m, clock, zone=ring_zone(300)).deploy()
    assert rep.empty and m.remaining == 0 and rep.deployed == 108 and rep.misses == 0
    assert rep.taps == 108                                         # bosuna dokunus yok
    assert set(rep.sides) == {"sag ust", "sag alt", "sol alt", "sol ust"}
    assert all(abs(v - 27) <= 1 for v in rep.sides.values()), rep.sides   # dortte bir
    assert all(D.tappable(p) for p in m.drops)
    assert all(312 <= r_of(p) <= 312 + 24 + 1 for p in m.drops)    # cizgi + pay + rastgele derinlik
    for name, lo, hi in D.SIDES:                                   # her kenarda dagilmis
        on = [deg_of(p) % 360 for p in m.drops if lo <= (deg_of(p) - lo) % 360 + lo < hi]
        assert len({round(a) for a in on}) >= 15, name
    assert clock.now < 15


def test_points_differ_every_attack(fake_imaging):
    a = deployer(FakeMap(108, 300), Clock(), zone=ring_zone(300), seed=1).deploy()
    b = deployer(FakeMap(108, 300), Clock(), zone=ring_zone(300), seed=2).deploy()
    assert len(set(a.points)) > 100 and not set(a.points) & set(b.points)


def test_side_steps_out_when_line_is_too_small(fake_imaging):
    """Cizgi tahmini gercek sinirin icindeyse grup birlik birakmaz; o kenar disari kayar ve sonunda kart bosalir."""
    clock, m = Clock(), FakeMap(total=108, radius=380)
    rep = deployer(m, clock, zone=ring_zone(300)).deploy()
    assert rep.empty and m.remaining == 0 and rep.deployed == 108
    assert rep.misses > 0 and all(r_of(p) >= 380 for p in m.drops)
    assert len(rep.sides) == 4


def test_no_line_uses_rough_diamond(fake_imaging):
    clock, m = Clock(), FakeMap(total=108, radius=260)
    rep = deployer(m, clock).deploy()                              # zone yok
    assert rep.zone_coverage is None and rep.empty and m.remaining == 0 and len(rep.sides) == 4


def test_low_coverage_line_is_ignored(fake_imaging):
    det = np.zeros(180, bool)
    det[:10] = True
    dep = deployer(FakeMap(108, 260), Clock(), zone=ring_zone(100, det))
    assert dep.zone is None                                        # kapsama 0.06 < 0.3


def test_gives_up_when_nothing_deploys(fake_imaging):
    clock, m = Clock(), FakeMap(total=117, radius=10_000)
    rep = deployer(m, clock, reader=117, zone=ring_zone(300)).deploy()
    assert rep.deployed == 0 and m.remaining == 117 and not rep.empty
    assert rep.taps <= 2 * 117                                     # sinirsiz dokunmaz


def test_skips_empty_card(fake_imaging):
    clock, m = Clock(), FakeMap(total=0, radius=0)
    rep = deployer(m, clock, reader=None).deploy()
    assert rep.deployed == 0 and m.taps == [] and rep.goblin_missing   # bos karta dokunulmaz bile


def test_unread_count_uses_default_and_finishes(fake_imaging):
    clock, m = Clock(), FakeMap(total=117, radius=300)
    rep = deployer(m, clock, reader=None, zone=ring_zone(300)).deploy()
    assert rep.initial is None and rep.empty and m.remaining == 0 and rep.deployed == rep.hits >= 117


def test_selection_animation_is_not_mistaken_for_a_drop(fake_imaging):
    """Kart kalkma animasyonu bitmeden alinan taban, ilk grubu gecerli gosteriyordu."""
    clock, m = Clock(), FakeMap(total=108, radius=380, anim=3)
    rep = deployer(m, clock, zone=ring_zone(300)).deploy()
    assert rep.empty and m.remaining == 0 and rep.misses >= 4      # her kenarin ilk grubu bos sayildi, disari kaydi
    assert all(r_of(p) >= 380 for p in m.drops)


def test_polar_and_diamond():
    p = D.polar(0.0, 100)
    assert r_of(p) == pytest.approx(100) and deg_of(p) == pytest.approx(0)
    assert D.diamond_radius(0.0) == pytest.approx(430) and D.diamond_radius(math.pi / 2) == pytest.approx(322)


def test_real_scout_points_stay_outside_the_base():
    """Gercek kesif karesi (PNG): dort kenarda da nokta var; ust ortadaki kirmizimsi bina cizgi sanilip
    usun icine nokta dusmuyor (eskiden 650-700, 100-140 px civarina dusuyordu)."""
    from cocganimetbotu.perception.deploy_zone import DeployZone

    frame = imread(Path(__file__).parent / "fixtures" / "zone" / "scout_png_1.png")
    dep = D.GoblinDeployer(lambda p: None, lambda t: frame, None, BAR, zone=DeployZone.from_frame(frame),
                           rng=random.Random(7))
    for k, (name, _, _) in enumerate(D.SIDES):
        pts = [dep._random_point(k, 0.0) for _ in range(60)]
        assert all(p is not None for p in pts), name
        for x, y in pts:
            assert D.tappable((x, y))
            assert not (580 <= x * 1280 <= 720 and 80 <= y * 720 <= 170), (name, x * 1280, y * 720)


def test_partial_line_is_used_and_unseen_sides_stay_outside(fake_imaging):
    """Cizgi yalnizca bir kenarda gorulduyse (kapsama 0.2) yine kullanilir; gorulmeyen kenarlar kaba sinirdan
    ice girmez (eskiden 0.3 altinda tum tahmin atiliyor, buyuk usse kucuk eskenar dortgenle dokunuluyordu)."""
    det = np.zeros(180, bool)
    det[:36] = True                                                # 0-72 derece: sag alt
    clock, m, zone = Clock(), FakeMap(total=108, radius=300), ring_zone(300, det)
    rep = deployer(m, clock, zone=zone).deploy()
    assert rep.zone_coverage == 0.2 and rep.empty and m.remaining == 0 and rep.misses == 0
    assert len(rep.sides) == 4
    unseen = [p for p in m.drops if not zone.detected_at(math.radians(deg_of(p)))]
    assert unseen and all(r_of(p) >= D.diamond_radius(math.radians(deg_of(p))) + 40 - 1 for p in unseen)


def test_partial_misses_push_all_sides_out_in_tail(fake_imaging):
    """Gruplarin yalnizca bir kismi yasak bolgeye duserse (fark edilemez) paylar biter ama kart bosalmaz; ek
    turlarda tum kenarlar disari kayar ve kart bosalir."""
    clock, m = Clock(), FakeMap(total=108, radius=325)            # cizgi 300: 312-336 arasi kismen icerde
    rep = deployer(m, clock, zone=ring_zone(300)).deploy()
    assert rep.empty and m.remaining == 0 and rep.deployed == 108
    assert rep.tail_rounds >= 1 and rep.taps < 2 * 108


# -- us ici yanlis cizgi (2026-12-11: kirmizimsi surlar cizgi sanildi) ---------------------------------


class DiamondMap(FakeMap):
    """Gercege yakin harita: sinir, kaba eskenar dortgenin `ratio` kati."""

    def __init__(self, total: int, ratio: float, anim: int = 0) -> None:
        super().__init__(total, 0.0, anim)
        self.ratio = ratio

    def tap(self, p):
        if not on_card(p, GOB) and self.remaining > 0 and D._ratio(p) < self.ratio:
            self.taps.append(p)
            return
        super().tap(p)


def diamond_zone(ratio_fn, detected=None):
    from cocganimetbotu.perception.deploy_zone import DeployZone

    n = 180
    angles = np.linspace(0, 2 * math.pi, n, endpoint=False)
    radii = np.array([ratio_fn(a) * D.diamond_radius(a) for a in angles])
    det = np.ones(n, bool) if detected is None else detected
    return DeployZone(angles, radii, det, [])


def wall_line(a):
    """Sag yari: gercek cizgi (1.12); sol yari: us icindeki sur (0.6) cizgi sanilmis."""
    return 1.12 if math.cos(a) > 0 else 0.6


def test_line_inside_the_base_is_rejected(fake_imaging):
    clock, m = Clock(), DiamondMap(total=108, ratio=1.1)
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), BAR, zone=diamond_zone(wall_line), clock=clock,
                           sleep=clock.sleep, rng=random.Random(3)).deploy()
    assert rep.zone_rejected > 0.3                       # sol yarinin "cizgisi" yok sayildi
    assert rep.empty and m.remaining == 0 and rep.misses == 0
    assert rep.taps <= 112


def test_without_filter_wall_line_wastes_taps(fake_imaging):
    """Karsilastirma: filtre kapaliyken ayni harita bos gruplar uretir (eski davranis)."""
    clock, m = Clock(), DiamondMap(total=108, ratio=1.1)
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), BAR, zone=diamond_zone(wall_line), clock=clock,
                           sleep=clock.sleep, rng=random.Random(3), min_line_ratio=0.0).deploy()
    assert rep.misses >= 2


def test_missed_side_jumps_to_depth_that_worked_elsewhere(fake_imaging):
    """Bir kenarin tahmini cok iceride (filtreyi gecen 0.92), digerleri dogru: o kenar 30 px'lik adimlarla
    surunmek yerine diger kenarlarda birlik cikan derinlige atlar; birkac kucuk bos grupta kalir."""
    def line(a):
        return 0.92 if -math.pi / 2 < a - 2 * math.pi * (a > math.pi) < 0 else 1.22
    clock, m = Clock(), DiamondMap(total=108, ratio=1.2)
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), BAR, zone=diamond_zone(line), clock=clock,
                           sleep=clock.sleep, rng=random.Random(5)).deploy()
    assert rep.empty and m.remaining == 0
    assert rep.misses <= 2
    wasted = len(rep.missed)
    assert wasted <= 12 + 5                              # ilk grup (8-12) + en fazla bir kucuk deneme grubu (3-5)
    assert rep.taps <= 108 + wasted + 16                  # en fazla bir ek tur (4 kenar x 2-4)


def test_probe_chunks_are_small_after_a_miss(fake_imaging):
    clock, m = Clock(), FakeMap(total=108, radius=380)
    rep = deployer(m, clock, zone=ring_zone(300)).deploy()
    first_miss_side_points = len(rep.missed)
    assert rep.empty and m.remaining == 0
    # bos gruplarin ilki 8-12'lik, sonrakiler en fazla probe_chunk (3-5) dokunus
    assert first_miss_side_points <= 4 * 12 + 4 * 5 * 3


def test_group_sizes_and_select_waits_are_random(fake_imaging, monkeypatch):
    """Deneme/kalan grup boylari ve kart secimindeki beklemeler sabit degil (2026-12-22 kullanici istegi)."""
    clock, m = Clock(), FakeMap(total=108, radius=300)
    dep = deployer(m, clock, zone=ring_zone(300))
    probes = {dep._pick_int(dep.probe_chunk) for _ in range(200)}
    tails = {dep._pick_int(dep.tail_chunk) for _ in range(200)}
    assert probes == {3, 4, 5} and tails == {2, 3, 4}
    sleeps = []
    real = clock.sleep
    monkeypatch.setattr(clock, "sleep", lambda s: (sleeps.append(s), real(s)))
    dep.sleep = clock.sleep
    dep.card = GOB
    for _ in range(20):
        dep._select_slot(max_wait_s=0.5)
    first = [s for s in sleeps if 0.2 <= s <= 0.3]
    polls = [s for s in sleeps if 0.1 <= s <= 0.15]
    assert len(set(first)) > 10 and len(set(polls)) > 10
    assert all(0.1 <= s <= 0.3 for s in sleeps)


def test_select_not_settling_still_deploys(fake_imaging, monkeypatch):
    monkeypatch.setattr(D, "slot_selected", lambda f, s: False)
    clock, m = Clock(), FakeMap(total=108, radius=300)
    rep = deployer(m, clock, zone=ring_zone(300)).deploy()
    assert rep.empty and m.remaining == 0


def test_restricted_zone_refills_from_outer_line():
    z = diamond_zone(wall_line)
    kept = z.restricted(lambda a: 0.9 * D.diamond_radius(a))
    assert kept.detected.sum() < z.detected.sum()
    left = math.pi                                       # sol: artik cizgi yok, tahmin icerde degil
    assert not kept.detected_at(left)
    assert z.restricted(lambda a: 0.0) is z


def test_never_taps_beyond_the_map_edge(fake_imaging):
    """Ek turlar kenarlari disari iter ama haritanin disina (eskenar dortgenin 1.5 kati) tasimaz."""
    clock, m = Clock(), DiamondMap(total=108, ratio=1.7)      # hicbir yerde birakilamiyor
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), BAR, zone=None, clock=clock, sleep=clock.sleep,
                           rng=random.Random(2)).deploy()
    assert not rep.empty and rep.points
    assert max(D._ratio(p) for p in rep.points) <= 1.5 + 1e-6


def test_weak_line_coverage_falls_back_to_diamond(fake_imaging):
    det = np.zeros(180, bool)
    det[:27] = True                                            # %15
    clock, m = Clock(), FakeMap(total=108, radius=300)
    rep = deployer(m, clock, zone=ring_zone(300, det)).deploy()
    assert rep.zone_coverage is None or rep.zone_coverage >= 0.2


def test_blind_start_is_outside_typical_boundary(fake_imaging):
    """Cizgi yokken ilk noktalar eskenar dortgenin en az 1.22 katinda (2026-12-11: bos dokunuslar 1.10-1.24)."""
    clock, m = Clock(), DiamondMap(total=108, ratio=1.2)
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), BAR, zone=None, clock=clock, sleep=clock.sleep,
                           rng=random.Random(4)).deploy()
    assert rep.empty and rep.misses == 0 and rep.tail_rounds == 0
    assert min(D._ratio(p) for p in rep.points) >= 1.22 - 1e-6


# -- goblin karti yok / kahramanlar -----------------------------------------------------------------


def test_missing_goblin_card_deploys_nothing(fake_imaging):
    clock, m = Clock(), FakeMap(total=108, radius=300)
    rep = deployer(m, clock, zone=ring_zone(300), bar=lambda f: TroopBar(None, [])).deploy()
    assert rep.goblin_missing and m.taps == [] and rep.deployed == 0


KING = Card("hero.minion_prince", 346, 652, 1.0)
WARDEN = Card("hero.grand_warden", 540, 652, 1.0)


class HeroMap(FakeMap):
    """Kahraman karti secilince sonraki saha dokunusu kahramani birakir (sinirin disindaysa); birakilmis
    kahramanin kartina dokunmak ozelligi kullanir. Kare: [0,0,2] = birakilan kahraman sayisi."""

    def __init__(self, *a, refuse=(), lift_frames=0, **k):
        super().__init__(*a, **k)
        self.cards = (KING, WARDEN)
        self.selected = None
        self.placed: list[str] = []
        self.hero_points: dict[str, list] = {}
        self.abilities: list[str] = []
        self.refuse = set(refuse)
        self.lift_frames = lift_frames      # kart secilince bu kadar kare boyunca resim degisiyor (animasyon)
        self.lift_left = 0

    def tap(self, p):
        card = next((c for c in self.cards if on_card(p, c)), None)
        if card is not None:
            name = card.label
            self.taps.append(p)
            if name in self.placed:
                self.abilities.append(name)
            else:
                self.selected = name
                self.lift_left = self.lift_frames
            return
        if self.selected is not None:
            self.taps.append(p)
            self.hero_points.setdefault(self.selected, []).append(p)
            if self.selected not in self.refuse and r_of(p) >= self.radius:
                self.placed.append(self.selected)
                self.selected = None
            return
        super().tap(p)

    def grab(self, t):
        f = super().grab(t)
        f[0, 0, 2] = len(self.placed) * 10 + self.lift_left      # kart resmi: birakilanlar + animasyon evresi
        self.lift_left = max(0, self.lift_left - 1)
        f[1, 0, 0] = {None: 0, KING.label: 1, WARDEN.label: 2}[self.selected]
        return f


@pytest.fixture
def hero_imaging(fake_imaging, monkeypatch):
    ids = {KING.label: 1, WARDEN.label: 2}
    monkeypatch.setattr(D, "card_face", lambda f, c: np.array([float(f[0, 0, 2]) * 3]))
    monkeypatch.setattr(D, "slot_selected", lambda f, c: c is GOB or int(f[1, 0, 0]) == ids.get(c.label))


def test_heroes_deployed_after_goblins_then_abilities_used(hero_imaging):
    clock, m = Clock(), HeroMap(total=108, radius=300)
    rep = deployer(m, clock, zone=ring_zone(300), bar=lambda f: TroopBar(GOB, [KING, WARDEN])).deploy()
    assert rep.empty and m.remaining == 0
    assert m.placed == ["minion prince", "grand warden"] and rep.heroes == m.placed
    assert m.abilities == ["minion prince", "grand warden"] and rep.abilities == m.abilities
    assert rep.heroes_found == ["minion prince", "grand warden"] and rep.heroes_failed == []
    # sira: once butun goblinler, sonra kahramanlar, en son ozellikler
    king_taps = [i for i, p in enumerate(m.taps) if on_card(p, KING)]
    field = [p for p in m.taps[:king_taps[0]] if not any(on_card(p, c) for c in (GOB, KING, WARDEN))]
    assert len(king_taps) == 2 and len(field) == 108
    assert next(i for i, p in enumerate(m.taps) if on_card(p, WARDEN)) < king_taps[1]


def test_card_taps_spread_within_10_px(hero_imaging):
    """Karta her dokunus ortanin +-10 px cevresinde rastgele bir noktaya (2026-12-22 kullanici istegi)."""
    clock, m = Clock(), HeroMap(total=108, radius=300)
    deployer(m, clock, zone=ring_zone(300), bar=lambda f: TroopBar(GOB, [KING, WARDEN])).deploy()
    card_taps = [p for p in m.taps if any(on_card(p, c, px=60) for c in (GOB, KING, WARDEN))]
    assert len(card_taps) >= 5 and all(any(on_card(p, c) for c in (GOB, KING, WARDEN)) for p in card_taps)
    assert len(set(card_taps)) == len(card_taps)          # hicbiri ayni noktaya degil


def test_hero_that_cannot_be_placed_only_warns(hero_imaging):
    clock, m = Clock(), HeroMap(total=108, radius=300, refuse={"minion prince"})
    rep = deployer(m, clock, zone=ring_zone(300), bar=lambda f: TroopBar(GOB, [KING, WARDEN])).deploy()
    assert rep.empty and rep.heroes == ["grand warden"] and rep.heroes_failed == ["minion prince"]
    assert m.abilities == ["grand warden"]


def test_no_heroes_is_fine(hero_imaging):
    clock, m = Clock(), HeroMap(total=108, radius=300)
    rep = deployer(m, clock, zone=ring_zone(300)).deploy()
    assert rep.empty and rep.heroes == [] and rep.heroes_found == [] and m.abilities == []


def test_heroes_dropped_at_one_spot_within_10_px(hero_imaging):
    clock, m = Clock(), HeroMap(total=108, radius=300)
    deployer(m, clock, zone=ring_zone(300), bar=lambda f: TroopBar(GOB, [KING, WARDEN])).deploy()
    pts = [p for v in m.hero_points.values() for p in v]
    assert len(pts) == 2
    xs, ys = [p[0] * 1280 for p in pts], [p[1] * 720 for p in pts]
    assert max(xs) - min(xs) <= 20 and max(ys) - min(ys) <= 20


def test_selection_animation_is_not_taken_as_deploy(hero_imaging):
    """Kart secilince resmi birkac kare boyunca degisiyor; bu "birakildi" sanilmamali (2026-12-21: 4 kahramandan
    2'si birakilmadigi halde birakildi sayildi). Burada kahraman hic birakilamiyor."""
    clock, m = Clock(), HeroMap(total=108, radius=300, refuse={"minion prince"}, lift_frames=3)
    rep = deployer(m, clock, zone=ring_zone(300), bar=lambda f: TroopBar(GOB, [KING])).deploy()
    assert rep.heroes == [] and rep.heroes_failed == ["minion prince"] and m.abilities == []
