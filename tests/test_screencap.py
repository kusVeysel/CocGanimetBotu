import struct

import numpy as np
import pytest

from cocganimetbotu.device.base import DeviceError
from cocganimetbotu.device.capture import ScreencapCapture, parse_screencap_raw


def _raw(w, h, fmt, header_len, rgba):
    header = struct.pack("<III", w, h, fmt) + (b"\0\0\0\0" if header_len == 16 else b"")
    return header + np.tile(np.array(rgba, np.uint8), (h, w, 1)).tobytes()


@pytest.mark.parametrize("header_len", [12, 16])
def test_rgba_to_bgr(header_len):
    img = parse_screencap_raw(_raw(4, 3, 1, header_len, (10, 20, 30, 255)))
    assert img.shape == (3, 4, 3)
    assert tuple(img[0, 0]) == (30, 20, 10)


def test_bgra_format():
    img = parse_screencap_raw(_raw(2, 2, 5, 16, (10, 20, 30, 255)))
    assert tuple(img[1, 1]) == (10, 20, 30)


def test_truncated_data_rejected():
    data = _raw(4, 3, 1, 16, (0, 0, 0, 255))[:-5]
    with pytest.raises(DeviceError):
        parse_screencap_raw(data)


def test_capture_increments_seq():
    cap = ScreencapCapture(lambda cmd: _raw(2, 2, 1, 16, (1, 2, 3, 255)))
    a, b = cap.grab(), cap.grab()
    assert b.seq == a.seq + 1 and b.ts >= a.ts
