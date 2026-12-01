"""Minimal ISO-TP (ISO 15765-2) over python-can: single, first, consecutive and flow-control frames."""
import time
import can

PAD = 0xCC


class IsoTpError(Exception):
    pass


class IsoTpLink:
    def __init__(self, bus, tx_id, rx_id, block_size=0, st_min_ms=0):
        self.bus, self.tx_id, self.rx_id = bus, tx_id, rx_id
        self.block_size, self.st_min_ms = block_size, st_min_ms

    def _send_frame(self, data):
        data = bytes(data) + bytes([PAD]) * (8 - len(data))
        self.bus.send(can.Message(arbitration_id=self.tx_id, data=data, is_extended_id=False))

    def _recv_frame(self, timeout):
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return None
            msg = self.bus.recv(left)
            if msg is not None and msg.arbitration_id == self.rx_id:
                return bytes(msg.data)

    def send(self, payload, timeout=1.0):
        if len(payload) <= 7:
            self._send_frame([len(payload)] + list(payload))
            return
        if len(payload) > 4095:
            raise IsoTpError("ISO-TP on classic CAN carries at most 4095 bytes")
        n = len(payload)
        self._send_frame([0x10 | (n >> 8), n & 0xFF] + list(payload[:6]))
        offset, sn = 6, 1
        while offset < n:
            fc = self._recv_frame(timeout)                       # wait for flow control
            if fc is None or (fc[0] >> 4) != 0x3:
                raise IsoTpError("no flow control from receiver")
            if fc[0] & 0x0F == 0x2:
                raise IsoTpError("receiver reported overflow")
            if fc[0] & 0x0F == 0x1:
                continue                                         # WAIT: keep waiting
            bs, st = fc[1], fc[2]
            sent_in_block = 0
            while offset < n and (bs == 0 or sent_in_block < bs):
                chunk = payload[offset:offset + 7]
                self._send_frame([0x20 | sn] + list(chunk))
                offset += len(chunk)
                sn = (sn + 1) & 0x0F
                sent_in_block += 1
                if st and st <= 0x7F:
                    time.sleep(st / 1000.0)                      # honour STmin

    def recv(self, timeout=1.0):
        f = self._recv_frame(timeout)
        if f is None:
            return None
        pci = f[0] >> 4
        if pci == 0x0:
            return f[1:1 + (f[0] & 0x0F)]
        if pci != 0x1:
            return None                                          # ignore stray frames
        n = ((f[0] & 0x0F) << 8) | f[1]
        data = bytearray(f[2:8])
        self._send_frame([0x30, self.block_size, self.st_min_ms])
        sn, in_block = 1, 0
        while len(data) < n:
            cf = self._recv_frame(timeout)
            if cf is None:
                raise IsoTpError("timeout waiting for consecutive frame")
            if (cf[0] >> 4) != 0x2 or (cf[0] & 0x0F) != sn:
                raise IsoTpError("consecutive frame out of sequence")
            data += cf[1:1 + min(7, n - len(data))]
            sn = (sn + 1) & 0x0F
            in_block += 1
            if self.block_size and in_block == self.block_size and len(data) < n:
                in_block = 0
                self._send_frame([0x30, self.block_size, self.st_min_ms])
        return bytes(data)
