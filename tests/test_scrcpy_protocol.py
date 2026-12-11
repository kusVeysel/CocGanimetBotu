"""scrcpy v5 protokolu: mesaj kodlama, baslik ayristirma, H.264 cozme ve
istemcinin el sikisma sirasi (sahte adb ve sahte sunucu ile)."""

import io
import socket
import struct
import threading
import time
from fractions import Fraction

import av
import numpy as np
import pytest

from cocganimetbotu.config import ScrcpyConfig
from cocganimetbotu.device.scrcpy import (
    CODEC_H264,
    FLAG_CONFIG,
    FLAG_KEY_FRAME,
    FLAG_SESSION,
    H264StreamDecoder,
    MediaHeader,
    ScrcpyClient,
    SessionPacket,
    encode_key,
    encode_touch,
    parse_header,
    pressure_u16,
)
from cocganimetbotu.device.touch import ACTION_DOWN, ACTION_MOVE, ACTION_UP

# --- mesaj kodlama ---------------------------------------------------------


def test_touch_message_layout_matches_java_reader():
    msg = encode_touch(ACTION_DOWN, 1, 640, 360, (1280, 720), 1.0)
    assert len(msg) == 32
    # ControlMessageReader.parseInjectTouchEvent sirasi
    t, action, pid, x, y, w, h, pressure, action_button, buttons = struct.unpack(">BBqiiHHHII", msg)
    assert (t, action, pid, x, y, w, h) == (2, 0, 1, 640, 360, 1280, 720)
    assert pressure == 0xFFFF and action_button == 0 and buttons == 0


def test_key_message_layout():
    msg = encode_key(0, 4)
    assert len(msg) == 14
    assert struct.unpack(">BBiii", msg) == (0, 0, 4, 0, 0)


def test_pressure_fixed_point():
    assert pressure_u16(1.0) == 0xFFFF
    assert pressure_u16(0.0) == 0
    assert pressure_u16(0.5) == 0x8000


# --- baslik ayristirma -----------------------------------------------------


def test_parse_session_packet():
    hdr = struct.pack(">III", (FLAG_SESSION >> 32) | 1, 1280, 720)
    assert parse_header(hdr) == SessionPacket(1280, 720, True)


def test_parse_media_packets():
    cfg = struct.pack(">QI", FLAG_CONFIG, 25)
    assert parse_header(cfg) == MediaHeader(0, True, False, 25)
    key = struct.pack(">QI", FLAG_KEY_FRAME | 123456, 9000)
    assert parse_header(key) == MediaHeader(123456, False, True, 9000)


# --- H.264 akisi -----------------------------------------------------------


def _encode_frames(w: int, h: int, colors: list[tuple[int, int, int]]) -> tuple[bytes, list[bytes]]:
    """libx264 ile scrcpy'nin yaptigi gibi ayri config (SPS/PPS) + medya paketleri uretir."""
    enc = av.CodecContext.create("libx264", "w")
    enc.width, enc.height, enc.pix_fmt = w, h, "yuv420p"
    enc.time_base = Fraction(1, 30)
    enc.options = {"preset": "ultrafast", "tune": "zerolatency"}
    enc.flags = int(enc.flags) | int(av.codec.context.Flags.global_header)
    packets: list[bytes] = []
    for i, rgb in enumerate(colors):
        arr = np.zeros((h, w, 3), np.uint8)
        arr[:] = rgb
        frame = av.VideoFrame.from_ndarray(arr, format="rgb24").reformat(format="yuv420p")
        frame.pts = i
        packets += [bytes(p) for p in enc.encode(frame)]
    packets += [bytes(p) for p in enc.encode(None)]
    return bytes(enc.extradata), packets


def _scrcpy_video_stream(w: int, h: int, config: bytes, packets: list[bytes]) -> bytes:
    out = struct.pack(">III", FLAG_SESSION >> 32, w, h)
    out += struct.pack(">QI", FLAG_CONFIG, len(config)) + config
    for i, p in enumerate(packets):
        flags = FLAG_KEY_FRAME if i == 0 else 0
        out += struct.pack(">QI", flags | i * 33333, len(p)) + p
    return out


@pytest.fixture(scope="module")
def h264_sample():
    w, h = 320, 176
    colors = [(200, 30, 30)] * 3 + [(30, 30, 200)] * 3
    config, packets = _encode_frames(w, h, colors)
    return w, h, colors, config, packets


def _bytes_reader(data: bytes):
    buf = io.BytesIO(data)

    def read(n: int) -> bytes:
        chunk = buf.read(n)
        if len(chunk) < n:
            raise EOFError
        return chunk

    return read


def test_decoder_handles_session_config_and_frames(h264_sample):
    w, h, colors, config, packets = h264_sample
    dec = H264StreamDecoder(_bytes_reader(_scrcpy_video_stream(w, h, config, packets)))
    frames = []
    with pytest.raises(EOFError):
        while True:
            frames += dec.poll()
    assert dec.session_size == (w, h)
    assert len(frames) == len(colors)
    first = frames[0].to_ndarray(format="rgb24")
    last = frames[-1].to_ndarray(format="rgb24")
    assert first.shape == (h, w, 3)
    assert np.abs(first.reshape(-1, 3).mean(0) - colors[0]).max() < 12
    assert np.abs(last.reshape(-1, 3).mean(0) - colors[-1]).max() < 12


# --- istemci el sikismasi ----------------------------------------------------


class _FakeConn:
    def __init__(self, sock):
        self.conn = sock

    def close(self):
        self.conn.close()


class _FakeAdb:
    """adbutils.AdbDevice yerine gecer; scrcpy sunucusunun soket davranisini taklit eder."""

    def __init__(self, video_payload: bytes):
        self.video_payload = video_payload
        self.pushed = []
        self.shell_cmds = []
        self.attempts = 0
        self.video_srv, self.video_cli = socket.socketpair()
        self.ctl_srv, self.ctl_cli = socket.socketpair()
        self.log_srv, self.log_cli = socket.socketpair()
        self.control_connected = threading.Event()
        self.sync = self  # adbutils: device.sync.push(src, dst)

    def push(self, src, dst):
        self.pushed.append((src, dst))

    def shell(self, cmd, stream=False, timeout=None, **_):
        self.shell_cmds.append(cmd)
        if stream:
            self.log_srv.sendall(b"[server] INFO: Device: fake\n")
            return _FakeConn(self.log_cli)
        return ""

    def create_connection(self, network, name):
        from adbutils import AdbError

        assert name.startswith("scrcpy_")
        self.attempts += 1
        if self.attempts == 1:
            raise AdbError("henuz dinlemiyor")  # sunucu henuz hazir degil
        if self.attempts == 2:
            threading.Thread(target=self._serve_video, daemon=True).start()
            return self.video_cli
        self.control_connected.set()
        return self.ctl_cli

    def _serve_video(self):
        self.video_srv.sendall(b"\x00")  # dummy bayt
        # gercek sunucu cihaz bilgisini kontrol soketi baglaninca gonderir
        assert self.control_connected.wait(5)
        name = b"FakeDevice".ljust(64, b"\0")
        self.video_srv.sendall(name + CODEC_H264.to_bytes(4, "big") + self.video_payload)

    def close(self):
        for s in (self.video_srv, self.ctl_srv, self.log_srv):
            s.close()


def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        buf += sock.recv(n - len(buf))
    return buf


def test_client_handshake_frames_and_control(tmp_path, h264_sample):
    w, h, colors, config, packets = h264_sample
    server = tmp_path / "scrcpy-server"
    server.write_bytes(b"jar")
    adb = _FakeAdb(_scrcpy_video_stream(w, h, config, packets))
    client = ScrcpyClient(adb, ScrcpyConfig(connect_timeout_s=5), server, control=True)
    try:
        client.start()
        assert adb.pushed and adb.pushed[0][1].endswith(".jar")
        server_cmd = adb.shell_cmds[-1]
        assert "com.genymobile.scrcpy.Server 5.0.1" in server_cmd
        assert "tunnel_forward=true" in server_cmd and "audio=false" in server_cmd
        assert client.device_name == "FakeDevice"
        assert client.video_size == (w, h)

        deadline = time.monotonic() + 5
        while client.decoded_frames < len(colors) and time.monotonic() < deadline:
            time.sleep(0.01)
        frame = client.grab(timeout=1.0)
        assert frame.image.shape == (h, w, 3)
        assert np.abs(frame.image.reshape(-1, 3).mean(0) - colors[-1][::-1]).max() < 12  # BGR

        client.pointer(ACTION_DOWN, 0, (0.5, 0.5))
        client.pointer(ACTION_MOVE, 0, (0.75, 0.25))
        client.pointer(ACTION_UP, 0, (0.75, 0.25))
        msgs = [struct.unpack(">BBqiiHHHII", _recv_exact(adb.ctl_srv, 32)) for _ in range(3)]
        assert [m[1] for m in msgs] == [ACTION_DOWN, ACTION_MOVE, ACTION_UP]
        assert msgs[0][3:7] == (w // 2, h // 2, w, h)
        assert msgs[1][3:5] == (int(0.75 * w), int(0.25 * h))
        assert msgs[0][7] == 0xFFFF and msgs[2][7] == 0  # UP'ta basinc 0

        client.key("BACK")
        down, up = (struct.unpack(">BBiii", _recv_exact(adb.ctl_srv, 14)) for _ in range(2))
        assert down == (0, 0, 4, 0, 0) and up == (0, 1, 4, 0, 0)
    finally:
        client.close()
        adb.close()


def test_client_reports_missing_server_jar(tmp_path):
    from cocganimetbotu.device.base import DeviceError

    client = ScrcpyClient(_FakeAdb(b""), ScrcpyConfig(), tmp_path / "yok", control=True)
    with pytest.raises(DeviceError, match="fetch-deps"):
        client.start()
