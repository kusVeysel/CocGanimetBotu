"""scrcpy sunucusu ile dusuk gecikmeli video akisi ve dokunma kanali.

Protokol scrcpy v5.x sunucusuna goredir (kaynak: server/.../Streamer.java,
DesktopConnection.java, ControlMessageReader.java; doc/develop.md):

Video soketi (ilk soket):
    1 bayt    dummy (tunnel_forward=true oldugu icin)
    64 bayt   cihaz adi (NUL ile doldurulmus)
    4 bayt    codec id (u32 BE, "h264" = 0x68323634; 0 veya 1 = akis acilamadi)
    sonra 12 baytlik basliklarla paketler:
      - oturum paketi: ilk bit 1 -> [flags u32][genislik u32][yukseklik u32]
      - medya paketi : ilk bit 0 -> [config|key|pts u64][boyut u32] + veri

Kontrol soketi (ikinci soket, dummy bayt yok):
    INJECT_TOUCH_EVENT (32 bayt) ve INJECT_KEYCODE (14 bayt) mesajlari.
"""

from __future__ import annotations

import collections
import random
import socket
import struct
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import av
from loguru import logger

from cocganimetbotu.config import ScrcpyConfig
from cocganimetbotu.device.base import KEYCODES, DeviceDisconnected, DeviceError
from cocganimetbotu.device.capture import RawFrame
from cocganimetbotu.device.touch import ACTION_DOWN, ACTION_UP
from cocganimetbotu.geometry import NPoint, Size, to_px

CODEC_H264 = 0x68323634

MSG_INJECT_KEYCODE = 0
MSG_INJECT_TOUCH_EVENT = 2

KEY_ACTION_DOWN = 0
KEY_ACTION_UP = 1

FLAG_SESSION = 1 << 63
FLAG_CONFIG = 1 << 62
FLAG_KEY_FRAME = 1 << 61
PTS_MASK = FLAG_KEY_FRAME - 1

# type, action, pointer_id, x, y, screen_w, screen_h, pressure, action_button, buttons
_TOUCH = struct.Struct(">BBqiiHHHII")
# type, action, keycode, repeat, meta_state
_KEY = struct.Struct(">BBiii")

DEVICE_NAME_LEN = 64
REMOTE_JAR = "/data/local/tmp/cocganimetbotu-scrcpy-server.jar"


def pressure_u16(pressure: float) -> int:
    """scrcpy'nin u16 sabit noktali basinc kodlamasi (1.0 -> 0xffff)."""
    if pressure >= 1.0:
        return 0xFFFF
    return max(0, int(pressure * 65536))


def encode_touch(action: int, pointer_id: int, x: int, y: int, size: Size, pressure: float) -> bytes:
    w, h = size
    return _TOUCH.pack(MSG_INJECT_TOUCH_EVENT, action, pointer_id, x, y, w, h, pressure_u16(pressure), 0, 0)


def encode_key(action: int, keycode: int, repeat: int = 0, meta_state: int = 0) -> bytes:
    return _KEY.pack(MSG_INJECT_KEYCODE, action, keycode, repeat, meta_state)


@dataclass(frozen=True)
class SessionPacket:
    width: int
    height: int
    client_resized: bool


@dataclass(frozen=True)
class MediaHeader:
    pts: int
    config: bool
    key_frame: bool
    size: int


def parse_header(header: bytes) -> SessionPacket | MediaHeader:
    if len(header) != 12:
        raise ValueError("baslik 12 bayt olmali")
    first = int.from_bytes(header[:8], "big")
    if first & FLAG_SESSION:
        flags, width, height = struct.unpack(">III", header)
        return SessionPacket(width, height, bool(flags & 1))
    size = int.from_bytes(header[8:12], "big")
    return MediaHeader(first & PTS_MASK, bool(first & FLAG_CONFIG), bool(first & FLAG_KEY_FRAME), size)


def recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("akis kapandi")
        buf += chunk
    return bytes(buf)


class H264StreamDecoder:
    """scrcpy cerceve basliklariyla gelen H.264 akisini cozer. Soket bilmez, test edilebilir."""

    def __init__(self, read: Callable[[int], bytes]) -> None:
        self._read = read
        self._codec = av.CodecContext.create("h264", "r")
        try:
            self._codec.flags = int(self._codec.flags) | int(av.codec.context.Flags.low_delay)
        except (AttributeError, TypeError, ValueError):
            pass
        self._pending_config = b""
        self.session_size: Size | None = None

    def poll(self) -> list[av.VideoFrame]:
        """Bir paket okur, cozulen kareleri dondurur (oturum/config paketlerinde bos liste)."""
        header = parse_header(self._read(12))
        if isinstance(header, SessionPacket):
            self.session_size = (header.width, header.height)
            return []
        payload = self._read(header.size)
        if header.config:
            # SPS/PPS: bir sonraki medya paketinin onune eklenir (scrcpy istemcisi de boyle yapar).
            self._pending_config = payload
            return []
        if self._pending_config:
            payload = self._pending_config + payload
            self._pending_config = b""
        try:
            return list(self._codec.decode(av.Packet(payload)))
        except av.error.FFmpegError as e:
            logger.debug("H.264 paketi cozulemedi: {}", e)
            return []


class ScrcpyClient:
    """scrcpy sunucusunu baslatir; hem FrameSource hem PointerSink olarak kullanilir."""

    def __init__(self, adb_device, cfg: ScrcpyConfig, server_path: Path, control: bool = True) -> None:
        self._dev = adb_device
        self._cfg = cfg
        self._server_path = server_path
        self._control_enabled = control
        self._server_conn = None
        self._video: socket.socket | None = None
        self._control: socket.socket | None = None
        self._control_lock = threading.Lock()
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._latest: av.VideoFrame | None = None
        self._seq = 0
        self._ts = 0.0
        self._cache: tuple[int, object] | None = None
        self._dead: str | None = None
        self._server_log: collections.deque[str] = collections.deque(maxlen=60)
        self.device_name = ""
        self.video_size: Size | None = None
        self.decoded_frames = 0

    # -- yasam dongusu ---------------------------------------------------

    def start(self) -> None:
        if not self._server_path.exists():
            raise DeviceError(
                f"scrcpy sunucusu bulunamadi: {self._server_path}. Once `cocganimetbotu fetch-deps` calistirin."
            )
        self._kill_stale_servers()
        self._dev.sync.push(str(self._server_path), REMOTE_JAR)

        scid = random.getrandbits(31)
        socket_name = f"scrcpy_{scid:08x}"
        cmd = " ".join(self._server_args(scid))
        logger.debug("scrcpy sunucusu baslatiliyor: {}", cmd)
        self._server_conn = self._dev.shell(cmd, stream=True)
        self._spawn(self._log_loop, "scrcpy-log")

        deadline = time.monotonic() + self._cfg.connect_timeout_s
        self._video = self._connect(socket_name, deadline, expect_dummy=True)
        if self._control_enabled:
            # Sunucu, video soketinden hemen sonra kontrol soketini kabul eder; cihaz
            # bilgisi ancak ikisi de baglaninca gonderilir.
            self._control = self._connect(socket_name, deadline, expect_dummy=False)

        self._video.settimeout(self._cfg.connect_timeout_s)
        self.device_name = recv_exact(self._video, DEVICE_NAME_LEN).split(b"\0", 1)[0].decode("utf-8", "replace")
        codec_id = int.from_bytes(recv_exact(self._video, 4), "big")
        if codec_id in (0, 1):
            raise DeviceError(f"scrcpy video akisini acamadi (kod {codec_id}). Sunucu logu:\n{self.server_log()}")
        if codec_id != CODEC_H264:
            raise DeviceError(f"beklenmeyen codec id: {codec_id:#x}")
        self._video.settimeout(None)

        self._spawn(self._video_loop, "scrcpy-video")
        self._wait_first_frame(deadline)
        logger.info("scrcpy hazir: cihaz={}, video={}x{}", self.device_name, *self.video_size)

    def _server_args(self, scid: int) -> list[str]:
        c = self._cfg
        args = [
            f"CLASSPATH={REMOTE_JAR}",
            "app_process",
            "/",
            "com.genymobile.scrcpy.Server",
            c.version,
            f"scid={scid:08x}",
            "log_level=info",
            "audio=false",
            f"control={'true' if self._control_enabled else 'false'}",
            "tunnel_forward=true",
            "cleanup=true",
            "video_codec=h264",
            f"max_fps={c.max_fps}",
            f"video_bit_rate={c.video_bit_rate}",
            f"max_size={c.max_size}",
            "stay_awake=false",
            "power_off_on_close=false",
            "clipboard_autosync=false",
        ]
        if c.video_encoder:
            args.append(f"video_encoder={c.video_encoder}")
        return args

    def _kill_stale_servers(self) -> None:
        # Onceki, duzgun kapanmamis calismalardan kalan sunuculari temizle.
        try:
            self._dev.shell("pkill -f cocganimetbotu-scrcpy-server", timeout=5)
        except Exception as e:  # pkill yoksa ya da eslesme yoksa sorun degil
            logger.debug("eski sunucu temizligi atlandi: {}", e)

    def _connect(self, name: str, deadline: float, expect_dummy: bool) -> socket.socket:
        from adbutils import AdbError, Network

        last_error: Exception | None = None
        while time.monotonic() < deadline:
            if self._dead:
                raise DeviceError(f"scrcpy sunucusu kapandi. Sunucu logu:\n{self.server_log()}")
            try:
                sock = self._dev.create_connection(Network.LOCAL_ABSTRACT, name)
            except (AdbError, OSError) as e:
                last_error = e
                time.sleep(0.1)
                continue
            if not expect_dummy:
                return sock
            sock.settimeout(2.0)
            try:
                dummy = sock.recv(1)
            except OSError as e:
                dummy, last_error = b"", e
            if dummy:
                return sock
            sock.close()
            time.sleep(0.1)
        raise DeviceError(f"scrcpy soketine baglanilamadi ({last_error}). Sunucu logu:\n{self.server_log()}")

    def _wait_first_frame(self, deadline: float) -> None:
        with self._cond:
            while self._latest is None and not self._dead:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._cond.wait(remaining)
        if self._latest is None:
            raise DeviceError(f"scrcpy'den kare gelmedi ({self._dead or 'zaman asimi'}). Sunucu logu:\n{self.server_log()}")

    def _spawn(self, target: Callable[[], None], name: str) -> None:
        t = threading.Thread(target=target, name=name, daemon=True)
        t.start()
        self._threads.append(t)

    def close(self) -> None:
        self._stop.set()
        socks = [self._video, self._control, getattr(self._server_conn, "conn", None)]
        for s in socks:
            if s is None:
                continue
            try:
                s.shutdown(socket.SHUT_RDWR)  # bloklu recv() cagrilarini uyandirir
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass
        if self._server_conn is not None:
            try:
                self._server_conn.close()
            except Exception:
                pass
        for t in self._threads:
            t.join(timeout=2.0)
        with self._cond:
            self._dead = self._dead or "kapatildi"
            self._cond.notify_all()

    # -- arka plan dongüleri ----------------------------------------------

    def _video_loop(self) -> None:
        assert self._video is not None
        sock = self._video
        decoder = H264StreamDecoder(lambda n: recv_exact(sock, n))
        reason = "akis bitti"
        try:
            while not self._stop.is_set():
                frames = decoder.poll()
                if decoder.session_size and decoder.session_size != self.video_size:
                    self.video_size = decoder.session_size
                    logger.debug("scrcpy oturumu: {}x{}", *self.video_size)
                if frames:
                    if self.video_size is None:
                        self.video_size = (frames[-1].width, frames[-1].height)
                    now = time.monotonic()
                    with self._cond:
                        self._latest = frames[-1]
                        self._seq += 1
                        self._ts = now
                        self.decoded_frames += len(frames)
                        self._cond.notify_all()
        except (EOFError, OSError) as e:
            reason = f"video akisi koptu: {e}"
        finally:
            if not self._stop.is_set():
                logger.warning("scrcpy: {}", reason)
            with self._cond:
                self._dead = self._dead or reason
                self._cond.notify_all()

    def _log_loop(self) -> None:
        conn = self._server_conn
        buf = b""
        try:
            while not self._stop.is_set():
                chunk = conn.conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for raw in lines:
                    line = raw.decode("utf-8", "replace").rstrip()
                    if not line:
                        continue
                    self._server_log.append(line)
                    if "ERROR" in line or "Exception" in line:
                        logger.warning("scrcpy sunucusu: {}", line)
                    else:
                        logger.debug("scrcpy sunucusu: {}", line)
        except OSError:
            pass
        finally:
            if not self._stop.is_set():
                with self._cond:
                    self._dead = self._dead or "sunucu sureci sonlandi"
                    self._cond.notify_all()

    def server_log(self) -> str:
        return "\n".join(self._server_log) or "(bos)"

    # -- FrameSource ------------------------------------------------------

    def grab(self, after: float | None = None, timeout: float = 1.0) -> RawFrame:
        end = time.monotonic() + timeout
        with self._cond:
            while not self._dead and (self._latest is None or (after is not None and self._ts <= after)):
                remaining = end - time.monotonic()
                if remaining <= 0:
                    break  # ekran duraganken yeni kare gelmeyebilir; en son kare dondurulur
                self._cond.wait(remaining)
            if self._dead and not self._stop.is_set():
                raise DeviceDisconnected(f"scrcpy: {self._dead}")
            if self._latest is None:
                raise DeviceError("scrcpy'den henuz kare gelmedi")
            vf, seq, ts = self._latest, self._seq, self._ts
        if self._cache is None or self._cache[0] != seq:
            # Renk donusumu yalnizca kare istendiginde yapilir.
            self._cache = (seq, vf.to_ndarray(format="bgr24"))
        return RawFrame(self._cache[1], seq, ts)

    # -- PointerSink ------------------------------------------------------

    def pointer(self, action: int, pointer_id: int, p: NPoint) -> None:
        size = self.video_size
        if size is None:
            raise DeviceError("video boyutu henuz bilinmiyor")
        x, y = to_px(p, size)
        pressure = 0.0 if action == ACTION_UP else 1.0
        self._send(encode_touch(action, pointer_id, x, y, size, pressure))

    def key(self, name: str) -> None:
        code = KEYCODES.get(name.upper())
        if code is None:
            raise ValueError(f"bilinmeyen tus: {name}")
        self._send(encode_key(KEY_ACTION_DOWN, code) + encode_key(KEY_ACTION_UP, code))

    def _send(self, data: bytes) -> None:
        if self._control is None:
            raise DeviceError("scrcpy kontrol kanali kapali (control=false)")
        try:
            with self._control_lock:
                self._control.sendall(data)
        except OSError as e:
            raise DeviceDisconnected(f"scrcpy kontrol kanali koptu: {e}") from e


__all__ = [
    "ACTION_DOWN",
    "H264StreamDecoder",
    "ScrcpyClient",
    "encode_key",
    "encode_touch",
    "parse_header",
]
