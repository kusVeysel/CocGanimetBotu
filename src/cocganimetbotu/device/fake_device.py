"""Emulatorsuz test icin sahte cihaz.

Bir senaryo dosyasi ekranlari ve aralarindaki gecisleri tanimlar:

    start: home
    stopped: null                # stop_app sonrasi ekran (null: siyah ekran)
    screens:
      home:
        image: home.png          # senaryo dosyasina gore goreli yol
        on_tap:
          - rect: [0.0, 0.8, 0.15, 1.0]
            goto: army
        on_key: {BACK: home}
      army:
        image: {color: [40, 40, 120], text: ARMY}   # sentetik ekran
        after: {seconds: 2.0, goto: home}           # zamanla gecis
      scout_1:
        image: scout_1.png
        next: scout_2            # bu ekrandan bir kare alininca gecis
        on_drag: scout_3         # herhangi bir surukleme (or. liste kaydirma) bu ekrana gecirir

Butun eylemler `actions` listesine kaydedilir; testler bunlari dogrular.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import cv2
import numpy as np
import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from cocganimetbotu.device.base import Frame
from cocganimetbotu.geometry import NPoint, Rect, Size
from cocganimetbotu.imageio import imread


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SyntheticImage(_Strict):
    color: tuple[int, int, int] = (0, 0, 0)  # BGR
    text: str | None = None


class TapRule(_Strict):
    rect: tuple[float, float, float, float]
    goto: str


class AfterRule(_Strict):
    seconds: float
    goto: str


class FakeScreen(_Strict):
    image: str | SyntheticImage
    on_tap: list[TapRule] = []
    on_key: dict[str, str] = {}
    after: AfterRule | None = None
    next: str | None = None
    on_drag: str | None = None


class Scenario(_Strict):
    start: str
    stopped: str | None = None
    screens: dict[str, FakeScreen]

    @model_validator(mode="after")
    def _check_targets(self) -> Scenario:
        names = set(self.screens)
        targets = {self.start} | ({self.stopped} if self.stopped else set())
        for s in self.screens.values():
            targets |= {r.goto for r in s.on_tap} | set(s.on_key.values())
            if s.after:
                targets.add(s.after.goto)
            if s.next:
                targets.add(s.next)
            if s.on_drag:
                targets.add(s.on_drag)
        missing = targets - names
        if missing:
            raise ValueError(f"senaryoda tanimsiz ekran(lar): {sorted(missing)}")
        return self


@dataclass(frozen=True)
class Action:
    kind: str
    args: tuple
    screen: str


STOPPED = "__stopped__"


def render_synthetic(img: SyntheticImage, size: Size) -> np.ndarray:
    w, h = size
    out = np.full((h, w, 3), img.color, dtype=np.uint8)
    if img.text:
        scale = h / 240
        (tw, th), _ = cv2.getTextSize(img.text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        cv2.putText(out, img.text, ((w - tw) // 2, (h + th) // 2), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2)
    return out


class FakeDevice:
    def __init__(
        self,
        scenario: Scenario,
        base_dir: Path | None = None,
        reference_size: Size = (1280, 720),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.scenario = scenario
        self.reference_size = reference_size
        self.clock = clock
        self.actions: list[Action] = []
        self._images = {name: self._load(s.image, base_dir) for name, s in scenario.screens.items()}
        self._images[STOPPED] = np.zeros((reference_size[1], reference_size[0], 3), np.uint8)
        for img in self._images.values():
            img.setflags(write=False)  # cagiranlar kareyi yanlislikla degistirmesin
        self._seq = 0
        self._current = scenario.start
        self._entered = clock()

    @classmethod
    def from_file(cls, path: Path, reference_size: Size = (1280, 720), clock: Callable[[], float] = time.monotonic) -> FakeDevice:
        with path.open(encoding="utf-8") as f:
            scenario = Scenario.model_validate(yaml.safe_load(f))
        return cls(scenario, path.parent, reference_size, clock)

    @classmethod
    def from_images(cls, paths: list[Path], reference_size: Size = (1280, 720), loop: bool = False) -> FakeDevice:
        """Goruntuleri sirayla oynatir: her `capture` bir sonraki goruntuye gecer."""
        if not paths:
            raise ValueError("en az bir goruntu gerekli")
        names = [f"f{i:05d}" for i in range(len(paths))]
        screens = {}
        for i, (name, p) in enumerate(zip(names, paths)):
            nxt = names[i + 1] if i + 1 < len(names) else (names[0] if loop else None)
            screens[name] = FakeScreen(image=str(p.resolve()), next=nxt)
        return cls(Scenario(start=names[0], screens=screens), None, reference_size)

    def _load(self, image: str | SyntheticImage, base_dir: Path | None) -> np.ndarray:
        if isinstance(image, SyntheticImage):
            return render_synthetic(image, self.reference_size)
        path = Path(image)
        if not path.is_absolute() and base_dir is not None:
            path = base_dir / path
        img = imread(path)
        if img.shape[1::-1] != self.reference_size:
            img = cv2.resize(img, self.reference_size, interpolation=cv2.INTER_AREA)
        return img

    # -- durum ------------------------------------------------------------

    @property
    def current_screen(self) -> str:
        self._tick()
        return self._current

    def _go(self, name: str) -> None:
        self._current = name
        self._entered = self.clock()

    def _screen(self) -> FakeScreen | None:
        return self.scenario.screens.get(self._current)

    def _tick(self) -> None:
        for _ in range(100):  # dongusel 'after' tanimlarina karsi sinir
            s = self._screen()
            if not s or not s.after or self.clock() - self._entered < s.after.seconds:
                return
            self._go(s.after.goto)

    def _record(self, kind: str, *args) -> None:
        self._tick()
        self.actions.append(Action(kind, args, self._current))

    def actions_of(self, kind: str) -> list[Action]:
        return [a for a in self.actions if a.kind == kind]

    # -- Device -----------------------------------------------------------

    def capture(self, after: float | None = None, timeout: float = 1.0) -> Frame:
        self._tick()
        self._seq += 1
        frame = Frame(self._images[self._current], self._seq, self.clock())
        s = self._screen()
        if s and s.next:
            self._go(s.next)
        return frame

    def frame(self) -> np.ndarray:
        return self.capture().image

    def tap(self, p: NPoint, jitter: float | None = None, press_ms: float | None = None) -> None:
        self._record("tap", p)
        s = self._screen()
        if s:
            for rule in s.on_tap:
                if Rect.from_list(rule.rect).contains(p):
                    self._go(rule.goto)
                    return

    def drag(self, path: list[NPoint], duration_ms: int) -> None:
        self._record("drag", tuple(path), duration_ms)
        s = self._screen()
        if s and s.on_drag:
            self._go(s.on_drag)

    def hold(self, p: NPoint, duration_ms: int) -> None:
        self._record("hold", p, duration_ms)

    def pinch(self, center: NPoint, scale: float, duration_ms: int = 400) -> None:
        self._record("pinch", center, scale, duration_ms)

    def key(self, name: str) -> None:
        self._record("key", name.upper())
        s = self._screen()
        if s and name.upper() in s.on_key:
            self._go(s.on_key[name.upper()])

    def start_app(self) -> None:
        self._record("start_app")
        if self._current == STOPPED or (self.scenario.stopped and self._current == self.scenario.stopped):
            self._go(self.scenario.start)

    def stop_app(self) -> None:
        self._record("stop_app")
        self._go(self.scenario.stopped or STOPPED)

    def app_in_foreground(self) -> bool:
        return self.current_screen not in (STOPPED, self.scenario.stopped)

    def close(self) -> None:
        pass
