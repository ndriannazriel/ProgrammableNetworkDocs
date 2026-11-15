# Week 6 Lab — Virtualisation, Overlays and Software Forwarding

My addresses: NN = 99, NNNN = 2299 (IPv4 `10.99.0.0/16`, IPv6 `fd00:2299::/32`).
Raw outputs for every part are in [MyOwnDocs.txt](MyOwnDocs.txt); the VXLAN captures are in [../h2.txt](../h2.txt) (IPv4 underlay) and [../h2v6.txt](../h2v6.txt) (IPv6 underlay).

---

## 1. The Linux building blocks behind one Mininet host and one Mininet cable

**A host (h1)** is an ordinary `bash` process running in its own **network namespace**. `dump` gave h1 `pid=25`, and `lsns -t net` showed PID 25 (`bash … mininet:h1`) in its own namespace `4026532463`, separate from the container's root namespace `4026532392` (PID 1). The PIDs match, so the "host" is nothing more than that process and its namespace.

**A cable (h1 ↔ s1)** is a **veth pair**: two virtual interfaces joined back to back. One end, `h1-eth0@if3`, was moved into h1's namespace, so inside h1 `ip -br link` shows only `lo` and `h1-eth0`. The other end, `s1-eth1`, stays in the root namespace and is attached to **s1, a Linux bridge** (`LinuxBridge s1` in `dump`, because of `--switch lxbr`).

I rebuilt the same thing by hand in Part 2: namespaces `red`/`blue` (hosts), veth pairs `veth-red`↔`red-br` and `veth-blue`↔`blue-br` (cables) and bridge `br0` (switch). `bridge fdb show br br0` then listed the two hosts' MACs learned on `red-br` and `blue-br`.

## 2. MTU and throughput, underlay vs overlay

| | Underlay (`h1-eth0`, no tunnel) | Overlay (`vxlan100`, VXLAN over IPv4) | Overlay (`vxlan106`, VXLAN over IPv6) |
|---|---|---|---|
| MTU | 1500 | **1450** | **1430** |
| Largest `ping -M do -s` that worked | — | 1422 (1422 + 28 = 1450) | 1402 (1402 + 28 = 1430) |
| One byte more | — | 1423 → `message too long, mtu=1450` | 1403 → `message too long, mtu=1430` |
| iperf3 receiver rate | **73.1 Gbits/sec** | **44.8 Gbits/sec** | not measured |

The overlay reached about **61 %** of the underlay's throughput. Both numbers are very high because nothing leaves my laptop; the ratio is what matters. The overlay is slower because every packet is encapsulated on h1 and decapsulated on h2, and each packet carries 50 bytes less payload. The overlay run also had 2045 retransmissions against 47 on the underlay.

**The 50 bytes, header by header.** The MTU counts bytes from the IP header onward, so these are the bytes the tunnel adds to each packet before it reaches the underlay's 1500-byte limit:

| Header | Bytes | Why it's there |
|---|---|---|
| Outer IPv4 | 20 | carries the packet from VTEP `10.99.0.1` to VTEP `10.99.0.2` |
| UDP | 8 | VXLAN rides on UDP, destination port 4789 |
| VXLAN | 8 | flags + the 24-bit VNI (100) |
| Inner Ethernet | 14 | the inner (overlay) frame's own Ethernet header, now carried as data |
| **Total** | **50** | 1500 − 50 = **1450** |

My capture shows the layering. The first line is the **outer (underlay)** packet the tunnel added, `IP 10.99.0.1.43875 > 10.99.0.2.4789: VXLAN … vni 100`. The second line is the **inner (overlay)** packet carried inside it, which is the ping h1 actually sent: `IP 10.99.100.1 > 10.99.100.2: ICMP echo request`.

**Why 70 bytes over IPv6:** only the outer IP header changes. An IPv6 header is 40 bytes instead of IPv4's 20, so 40 + 8 + 8 + 14 = **70**, and 1500 − 70 = **1430**, which matches `vxlan106`'s MTU. The capture shows `IP6 fd00:2299::1 > fd00:2299::2.4789: VXLAN … vni 106` as the outer (underlay) packet, still carrying an IPv4 ping as the inner (overlay) packet (`10.99.106.1 > 10.99.106.2`). The overlay doesn't care what the underlay is.

## 3. Why small pings kept working during the MTU mismatch while TCP almost stopped

With `h2-eth0` set to MTU 1400:

| Test | Result |
|---|---|
| `ping` (84-byte packet) | 2/2 received |
| `ping -s 1400` (1428-byte packet) | 0/2 received, 100 % loss |
| iperf3 | **629 Kbits/sec** received (vs 44.8 Gbits/sec before); 0 bits/sec from second 1 onward, `Cwnd` stuck at 1.37 KBytes |

**The size limit:** `-s 1326` worked and `-s 1327` failed. 1326 + 28 (inner IP + ICMP) + 50 (VXLAN) = 1404, which is h2's MTU of 1400 plus the 4 bytes Linux allows on received frames for a VLAN tag.

**Where the packets died:** `s1-eth2 tx_dropped` and `h2-eth0 rx_dropped` both went from **59 to 62** after 3 large pings. s1 sent each frame towards h2, and h2 discarded it on arrival.

**Why the difference.** The packet passes two size checks:
1. On **h1**, the packet must fit `vxlan100`'s MTU (1450). A 1428-byte packet passes, so h1 encapsulates it and sends it as a 1478-byte packet.
2. On **h2**, the 1478-byte packet must fit `h2-eth0` (1400 + 4). It doesn't, so it is **dropped silently**: no error comes back to h1.

A small ping is about 134 bytes after encapsulation, far below 1404, so it gets through. TCP fills every segment up to the tunnel MTU (1450), so every full-size data segment becomes 1500 bytes on the underlay and is dropped. h1 never learns why, so TCP treats the losses as congestion: it retransmits the **same size** segments (which are dropped again) and shrinks its window. Only the small packets (handshake, ACKs) get through, so the connection looks "up" while no data arrives. This is the MTU **black hole**.

**The fix:** after `h2 ip link set h2-eth0 mtu 1500`, `ping -s 1400` got 2/2 replies and iperf3 recovered to **60.7 Gbits/sec**.

## 4. What a Docker container has that a Mininet host doesn't

| | Mininet host | Docker container |
|---|---|---|
| Network namespace (own interfaces, IPs, routes) | ✅ | ✅ (`eth0@if…`, a veth pair to Docker's bridge, like Part 2) |
| Own filesystem (mount namespace + image) | ❌ shares the lab container's files: `/tmp/h2.txt` written by h2 was read by `sh cat` | ✅ `/etc/os-release` says **Alpine Linux**, not my laptop's OS |
| Own process namespace (PID) | ❌ `lsns` from the root namespace saw every host's bash | ✅ `ps` listed only the container's own processes (`sleep 600`, `ps`) |
| Own hostname (UTS), resource limits (cgroups), packaged image | ❌ | ✅ |

A Mininet host is **just a network namespace**. A container is **a set of namespaces plus its own filesystem image**. That is why a router's whole software stack can be shipped and run as a container.

## 5. This VXLAN tunnel vs my Week 5 P4 tunnel

| | VXLAN (Week 6) | `myTunnel` in P4 (Week 5) |
|---|---|---|
| **Bytes added** | **50** over IPv4 (outer IP 20 + UDP 8 + VXLAN 8 + inner Ethernet 14), **70** over IPv6 | **4** (`proto_id` 16 bits + `dst_id` 16 bits), inserted after Ethernet with etherType `0x1212`; more once a hop-limit field is added |
| **Devices that must understand it** | Only the two **endpoints (VTEPs)**, h1 and h2. s1 forwarded the packets as ordinary UDP/IP, without knowing a tunnel existed. | **Every switch on the path.** Each switch must parse `myTunnel` and forward on `dst_id`. A switch whose parser doesn't know etherType `0x1212` can't see past the header. |
| **What stops a loop** | The **outer IP header's TTL**: any router in the underlay decrements it and drops the packet at 0. A VTEP also never sends a packet it received from the tunnel back into the tunnel. In this lab the underlay is a single bridge with no loop, and a bridge doesn't decrement TTL. | **Nothing** in the original program. Tunnelled packets are forwarded on `dst_id` only, so the inner IPv4 TTL is never decremented, and the s1↔s2 loop never stopped. That is why the Week 5 assignment added a **hop-limit field** to the tunnel header, decremented by each switch and dropped at 0. |

**The trade-off:** VXLAN costs more bytes per packet but runs over any existing IP network unchanged, because only the edges need to know about it. The P4 tunnel is far cheaper (4 bytes), but every switch on the path must be programmed to understand it, including for loop protection.
