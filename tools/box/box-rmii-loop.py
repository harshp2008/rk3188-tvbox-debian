#!/usr/bin/env python3
# box-rmii-loop.py: runs ON THE BOX (Debian, root). Measures frame loss on
# the RMII link alone, with the RTL8201F in digital loopback (BMCR bit 14:
# "loopback of transmit data nibbles to the receive data path"). Every frame
# the EMAC sends goes SoC TX pads -> PHY TXD sampling -> PHY RX path -> SoC RX
# pads -> EMAC; the wire, the router and Wi-Fi are not in the path.
#
# The caller puts the PHY into loopback first (box-rmii-loop.sh does it).
# This script only sends and counts:
#   box-rmii-loop.py IFACE COUNT SIZE[,SIZE...] [PPS]
# For each size it sends COUNT frames (ethertype 0x88b5, dst = own MAC,
# payload = sequence number + pseudo-random bytes) and counts those that come
# back intact (PACKET_HOST copies; the PACKET_OUTGOING copies are ignored).
# A frame with a bad FCS is dropped by the EMAC, so "lost" = damaged on the
# RMII path (or dropped for lack of RX buffers: rx_missed is printed too).
import socket, struct, sys, time, random, select

ETH_P = 0x88b5
iface, count = sys.argv[1], int(sys.argv[2])
sizes = [int(x) for x in sys.argv[3].split(",")]
pps = float(sys.argv[4]) if len(sys.argv) > 4 else 2000.0

mac = open("/sys/class/net/%s/address" % iface).read().strip()
macb = bytes(int(x, 16) for x in mac.split(":"))
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P))
s.bind((iface, ETH_P))
s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)

# One interface statistics counter from sysfs, -1 if absent.
def stat(name):
    try:
        return int(open("/sys/class/net/%s/statistics/%s" % (iface, name)).read())
    except OSError:
        return -1

rng = random.Random(1234)
for size in sizes:                      # size = frame length without FCS
    plen = size - 14
    body = bytes(rng.getrandbits(8) for _ in range(max(plen - 8, 0)))
    hdr = macb + macb + struct.pack("!H", ETH_P)
    m0, c0 = stat("rx_missed_errors"), stat("rx_crc_errors")
    got = set(); bad = 0; sent = 0
    gap = 1.0 / pps; t_next = time.monotonic(); t0 = t_next
    def drain(timeout):
        global bad
        while True:
            r, _, _ = select.select([s], [], [], timeout)
            if not r:
                return
            data, addr = s.recvfrom(2048)
            if addr[2] != socket.PACKET_HOST:
                continue
            if len(data) < 22 or data[14:22][:4] != struct.pack("!I", size):
                continue
            seq = struct.unpack("!I", data[18:22])[0]
            # the EMAC hands up the frame with its 4-byte FCS: compare only
            # the bytes that were sent
            if len(data) < size or data[22:size] != body[:size - 22]:
                bad += 1
            else:
                got.add(seq)
            timeout = 0
    for seq in range(count):
        frame = hdr + struct.pack("!II", size, seq) + body
        s.send(frame[:size])
        sent += 1
        t_next += gap
        d = t_next - time.monotonic()
        drain(d if d > 0 else 0)
    drain(0.5)
    dt = time.monotonic() - t0
    lost = sent - len(got)
    print("size %4d sent %6d back %6d lost %6d (%.3f %%) payload-mismatch %d "
          "rx_missed +%d rx_crc +%d  %.1f s" %
          (size, sent, len(got), lost, 100.0 * lost / sent, bad,
           stat("rx_missed_errors") - m0, stat("rx_crc_errors") - c0, dt),
          flush=True)
