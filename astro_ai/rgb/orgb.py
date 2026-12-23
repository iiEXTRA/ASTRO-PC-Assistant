"""Minimal OpenRGB SDK client (network protocol, versions 1-4).

Taken from the user's RAM RGB Control project (merged into ASTRO on 2026-12-05);
adds zone resizing for the motherboard ARGB headers.

No third-party dependencies. Talks to an OpenRGB server on TCP 6742.
"""
import socket
import struct
import threading
import queue

MAGIC = b"ORGB"
CLIENT_PROTOCOL = 4

REQUEST_CONTROLLER_COUNT = 0
REQUEST_CONTROLLER_DATA = 1
REQUEST_PROTOCOL_VERSION = 40
SET_CLIENT_NAME = 50
DEVICE_LIST_UPDATED = 100
RGBCONTROLLER_RESIZEZONE = 1000
RGBCONTROLLER_UPDATELEDS = 1050
RGBCONTROLLER_SETCUSTOMMODE = 1100
RGBCONTROLLER_UPDATEMODE = 1101
RGBCONTROLLER_SAVEMODE = 1102

DEVICE_TYPE_MOTHERBOARD = 0
DEVICE_TYPE_DRAM = 1

MODE_FLAG_HAS_SPEED = 1 << 0
MODE_FLAG_HAS_BRIGHTNESS = 1 << 4
MODE_FLAG_HAS_PER_LED_COLOR = 1 << 5
MODE_FLAG_HAS_MODE_SPECIFIC_COLOR = 1 << 6
MODE_FLAG_MANUAL_SAVE = 1 << 8

COLOR_MODE_PER_LED = 1
COLOR_MODE_MODE_SPECIFIC = 2


class Reader:
    def __init__(self, data):
        self.d = data
        self.p = 0

    def u16(self):
        v = struct.unpack_from("<H", self.d, self.p)[0]
        self.p += 2
        return v

    def u32(self):
        v = struct.unpack_from("<I", self.d, self.p)[0]
        self.p += 4
        return v

    def i32(self):
        v = struct.unpack_from("<i", self.d, self.p)[0]
        self.p += 4
        return v

    def string(self):
        n = self.u16()
        raw = self.d[self.p:self.p + n]
        self.p += n
        return raw.rstrip(b"\x00").decode("utf-8", "replace")

    def color(self):
        r, g, b, _ = struct.unpack_from("<BBBB", self.d, self.p)
        self.p += 4
        return (r, g, b)

    def skip(self, n):
        self.p += n


def pack_string(s):
    raw = s.encode("utf-8") + b"\x00"
    return struct.pack("<H", len(raw)) + raw


def pack_color(c):
    return struct.pack("<BBBB", int(c[0]) & 255, int(c[1]) & 255, int(c[2]) & 255, 0)


class Mode:
    def __init__(self):
        self.name = ""
        self.value = 0
        self.flags = 0
        self.speed_min = self.speed_max = 0
        self.brightness_min = self.brightness_max = 0
        self.colors_min = self.colors_max = 0
        self.speed = self.brightness = 0
        self.direction = 0
        self.color_mode = 0
        self.colors = []

    @classmethod
    def parse(cls, r, proto):
        m = cls()
        m.name = r.string()
        m.value = r.i32()
        m.flags = r.u32()
        m.speed_min = r.u32()
        m.speed_max = r.u32()
        if proto >= 3:
            m.brightness_min = r.u32()
            m.brightness_max = r.u32()
        m.colors_min = r.u32()
        m.colors_max = r.u32()
        m.speed = r.u32()
        if proto >= 3:
            m.brightness = r.u32()
        m.direction = r.u32()
        m.color_mode = r.u32()
        m.colors = [r.color() for _ in range(r.u16())]
        return m

    def pack(self, proto):
        b = pack_string(self.name)
        b += struct.pack("<iI", self.value, self.flags)
        b += struct.pack("<II", self.speed_min, self.speed_max)
        if proto >= 3:
            b += struct.pack("<II", self.brightness_min, self.brightness_max)
        b += struct.pack("<II", self.colors_min, self.colors_max)
        b += struct.pack("<I", self.speed)
        if proto >= 3:
            b += struct.pack("<I", self.brightness)
        b += struct.pack("<II", self.direction, self.color_mode)
        b += struct.pack("<H", len(self.colors))
        for c in self.colors:
            b += pack_color(c)
        return b

    def to_dict(self):
        return {
            "name": self.name,
            "has_speed": bool(self.flags & MODE_FLAG_HAS_SPEED),
            "has_brightness": bool(self.flags & MODE_FLAG_HAS_BRIGHTNESS),
            "has_color": bool(self.flags & (MODE_FLAG_HAS_MODE_SPECIFIC_COLOR | MODE_FLAG_HAS_PER_LED_COLOR)),
            "can_save": bool(self.flags & MODE_FLAG_MANUAL_SAVE),
        }


class Zone:
    def __init__(self, name, ztype, leds_count, leds_min=0, leds_max=0):
        self.name = name
        self.type = ztype
        self.leds_count = leds_count
        self.leds_min = leds_min
        self.leds_max = leds_max


class Controller:
    def __init__(self, index):
        self.index = index
        self.type = -1
        self.name = self.vendor = self.description = ""
        self.version = self.serial = self.location = ""
        self.modes = []
        self.active_mode = 0
        self.zones = []
        self.leds = []
        self.colors = []

    @classmethod
    def parse(cls, index, data, proto):
        c = cls(index)
        r = Reader(data)
        r.u32()  # data size
        c.type = r.i32()
        c.name = r.string()
        if proto >= 1:
            c.vendor = r.string()
        c.description = r.string()
        c.version = r.string()
        c.serial = r.string()
        c.location = r.string()
        num_modes = r.u16()
        c.active_mode = r.i32()
        c.modes = [Mode.parse(r, proto) for _ in range(num_modes)]
        for _ in range(r.u16()):
            name = r.string()
            ztype = r.i32()
            lmin = r.u32()
            lmax = r.u32()
            count = r.u32()
            matrix_len = r.u16()
            if matrix_len:
                r.skip(matrix_len)
            if proto >= 4:  # segments
                for _ in range(r.u16()):
                    r.string()
                    r.i32()
                    r.u32()
                    r.u32()
            c.zones.append(Zone(name, ztype, count, lmin, lmax))
        for _ in range(r.u16()):
            c.leds.append(r.string())
            r.u32()
        c.colors = [r.color() for _ in range(r.u16())]
        return c

    @property
    def key(self):
        return f"{self.name}|{self.location}"

    def mode_index(self, name):
        for i, m in enumerate(self.modes):
            if m.name.lower() == name.lower():
                return i
        return -1


class OpenRGBError(Exception):
    pass


class OpenRGBClient:
    def __init__(self, host="127.0.0.1", port=6742, name="ASTRO AI"):
        self.host, self.port, self.name = host, port, name
        self.sock = None
        self.proto = 0
        self.lock = threading.Lock()
        self.responses = {}
        self.device_list_changed = threading.Event()
        self.alive = False

    # ---------- connection ----------
    def connect(self, timeout=3.0):
        self.sock = socket.create_connection((self.host, self.port), timeout=timeout)
        self.sock.settimeout(None)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.alive = True
        threading.Thread(target=self._reader, daemon=True).start()
        self._send(0, REQUEST_PROTOCOL_VERSION, struct.pack("<I", CLIENT_PROTOCOL))
        try:
            data = self._wait(REQUEST_PROTOCOL_VERSION, 1.5)
            server = struct.unpack("<I", data[:4])[0]
        except OpenRGBError:
            server = 0
        self.proto = min(server, CLIENT_PROTOCOL)
        self._send(0, SET_CLIENT_NAME, self.name.encode() + b"\x00")

    def close(self):
        self.alive = False
        try:
            if self.sock:
                self.sock.close()
        except OSError:
            pass

    def _recv_exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("closed")
            buf += chunk
        return buf

    def _reader(self):
        try:
            while self.alive:
                head = self._recv_exact(16)
                if head[:4] != MAGIC:
                    raise ConnectionError("bad magic")
                dev, pid, size = struct.unpack("<III", head[4:])
                data = self._recv_exact(size) if size else b""
                if pid == DEVICE_LIST_UPDATED:
                    self.device_list_changed.set()
                    continue
                self.responses.setdefault((pid, dev), queue.Queue()).put(data)
        except (OSError, ConnectionError):
            pass
        self.alive = False

    def _send(self, dev, pid, data=b""):
        if not self.alive:
            raise OpenRGBError("not connected")
        pkt = MAGIC + struct.pack("<III", dev, pid, len(data)) + data
        with self.lock:
            try:
                self.sock.sendall(pkt)
            except OSError as e:
                self.alive = False
                raise OpenRGBError(str(e))

    def _wait(self, pid, timeout=5.0, dev=0):
        q = self.responses.setdefault((pid, dev), queue.Queue())
        try:
            return q.get(timeout=timeout)
        except queue.Empty:
            raise OpenRGBError(f"timeout waiting for packet {pid}")

    # ---------- requests ----------
    def controller_count(self):
        self._send(0, REQUEST_CONTROLLER_COUNT)
        return struct.unpack("<I", self._wait(REQUEST_CONTROLLER_COUNT)[:4])[0]

    def controller(self, idx):
        payload = struct.pack("<I", self.proto) if self.proto >= 1 else b""
        self._send(idx, REQUEST_CONTROLLER_DATA, payload)
        return Controller.parse(idx, self._wait(REQUEST_CONTROLLER_DATA, 8.0, dev=idx), self.proto)

    def controllers(self):
        return [self.controller(i) for i in range(self.controller_count())]

    def set_custom_mode(self, idx):
        self._send(idx, RGBCONTROLLER_SETCUSTOMMODE)

    def update_leds(self, idx, colors):
        body = struct.pack("<H", len(colors)) + b"".join(pack_color(c) for c in colors)
        self._send(idx, RGBCONTROLLER_UPDATELEDS, struct.pack("<I", len(body) + 4) + body)

    def _mode_packet(self, mode_idx, mode):
        body = struct.pack("<i", mode_idx) + mode.pack(self.proto)
        return struct.pack("<I", len(body) + 4) + body

    def update_mode(self, idx, mode_idx, mode):
        self._send(idx, RGBCONTROLLER_UPDATEMODE, self._mode_packet(mode_idx, mode))

    def save_mode(self, idx, mode_idx, mode):
        if self.proto < 3:
            raise OpenRGBError("server too old to save modes")
        self._send(idx, RGBCONTROLLER_SAVEMODE, self._mode_packet(mode_idx, mode))

    def resize_zone(self, idx, zone_idx, size):
        """Set how many LEDs an addressable header drives (e.g. D_LED1 -> fan hub sync)."""
        self._send(idx, RGBCONTROLLER_RESIZEZONE, struct.pack("<ii", zone_idx, size))
