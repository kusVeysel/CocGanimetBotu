"""Goblin konuslandirma: kart durumu (gercek goruntu) ve dort kenara rastgele birakma (sahte harita)."""

import math
import random
from pathlib import Path

import numpy as np
import pytest

from cocganimetbotu.brain import deploy as D
from cocganimetbotu.imageio import imread

F = Path(__file__).parent / "fixtures" / "screens"


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.now += dt


def test_slot_empty_on_real_frames():
    assert D.slot_empty(imread(F / "battle/battle_slot_empty.jpg"), 0)
    for name in ("battle/battle_start.jpg", "battle/battle_surrender.jpg", "scouting/scout_dead_base.jpg"):
        assert not D.slot_empty(imread(F / name), 0), name


def test_count_signature_changes_with_count():
    # Hepsi secili kart (beyaz cerceve); konuslandirici imzayi karti sectikten sonra alir.
    sel117 = D.count_signature(imread(F / "battle/battle_goblin_selected.jpg"), 0)
    sel99a = D.count_signature(imread(F / "battle/battle_deploying.jpg"), 0)
    sel99b = D.count_signature(imread(F / "battle/battle_surrender.jpg"), 0)
    assert int((sel99a ^ sel99b).sum()) < D.CHANGE_PIXELS
    assert int((sel117 ^ sel99a).sum()) >= D.CHANGE_PIXELS


def test_slot_selected_on_real_frames():
    assert D.slot_selected(imread(F / "battle/battle_goblin_selected.jpg"), 0)
    assert D.slot_selected(imread(F / "battle/battle_surrender.jpg"), 0)
    for name in ("battle/battle_start.jpg", "scouting/scout_dead_base.jpg", "scouting/scout_pale_1.jpg"):
        assert not D.slot_selected(imread(F / name), 0), name


def r_of(p) -> float:
    return math.hypot((p[0] - D.MAP_CENTER[0]) * D.REF[0], (p[1] - D.MAP_CENTER[1]) * D.REF[1])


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
        if p == D.SLOT_CENTERS[0]:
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
    return D.GoblinDeployer(m.tap, m.grab, Reader(reader), clock=clock, sleep=clock.sleep,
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
    assert rep.deployed == 0 and m.taps == []                      # bos karta dokunulmaz bile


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
    dep = D.GoblinDeployer(lambda p: None, lambda t: frame, None, zone=DeployZone.from_frame(frame),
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
        if p != D.SLOT_CENTERS[0] and self.remaining > 0 and D._ratio(p) < self.ratio:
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
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), zone=diamond_zone(wall_line), clock=clock,
                           sleep=clock.sleep, rng=random.Random(3)).deploy()
    assert rep.zone_rejected > 0.3                       # sol yarinin "cizgisi" yok sayildi
    assert rep.empty and m.remaining == 0 and rep.misses == 0
    assert rep.taps <= 112


def test_without_filter_wall_line_wastes_taps(fake_imaging):
    """Karsilastirma: filtre kapaliyken ayni harita bos gruplar uretir (eski davranis)."""
    clock, m = Clock(), DiamondMap(total=108, ratio=1.1)
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), zone=diamond_zone(wall_line), clock=clock,
                           sleep=clock.sleep, rng=random.Random(3), min_line_ratio=0.0).deploy()
    assert rep.misses >= 2


def test_missed_side_jumps_to_depth_that_worked_elsewhere(fake_imaging):
    """Bir kenarin tahmini cok iceride (filtreyi gecen 0.92), digerleri dogru: o kenar 30 px'lik adimlarla
    surunmek yerine diger kenarlarda birlik cikan derinlige atlar; birkac kucuk bos grupta kalir."""
    def line(a):
        return 0.92 if -math.pi / 2 < a - 2 * math.pi * (a > math.pi) < 0 else 1.22
    clock, m = Clock(), DiamondMap(total=108, ratio=1.2)
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), zone=diamond_zone(line), clock=clock,
                           sleep=clock.sleep, rng=random.Random(5)).deploy()
    assert rep.empty and m.remaining == 0
    assert rep.misses <= 2
    wasted = len(rep.missed)
    assert wasted <= 10 + 4                              # ilk grup + en fazla bir kucuk deneme grubu
    assert rep.taps <= 108 + wasted + 12                  # en fazla bir ek tur (4 kenar x 3)


def test_probe_chunks_are_small_after_a_miss(fake_imaging):
    clock, m = Clock(), FakeMap(total=108, radius=380)
    rep = deployer(m, clock, zone=ring_zone(300)).deploy()
    first_miss_side_points = len(rep.missed)
    assert rep.empty and m.remaining == 0
    # bos gruplarin ilki 10'luk, sonrakiler en fazla probe_chunk (4) dokunus
    assert first_miss_side_points <= 4 * 10 + 4 * 4 * 3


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
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), zone=None, clock=clock, sleep=clock.sleep,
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
    rep = D.GoblinDeployer(m.tap, m.grab, Reader(108), zone=None, clock=clock, sleep=clock.sleep,
                           rng=random.Random(4)).deploy()
    assert rep.empty and rep.misses == 0 and rep.tail_rounds == 0
    assert min(D._ratio(p) for p in rep.points) >= 1.22 - 1e-6
