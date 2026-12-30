#!/usr/bin/env python3
"""Test 7: the TX FIFO underflow (UFLO) of full-size Ethernet frames seen in
box test 6 (~6 % of frames > 1280 B). Kernel patches 0012 (arc_emac: UFLO
re-send "tx-retry", on-chip SRAM TX "tx-sram", failing frame lengths, frames
in flight at an underflow, R_POLLRATE knob) and 0013 (emac_rockchip: the
vendor kernel's CPU AXI bus QoS, private flag "vendor-qos", module
parameters, live QoS registers in ethtool -S); DT: the CPU AXI bus syscon and
an SRAM pool; diag qos; the out/test7 plan-B images. Laptop only."""
import glob
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import rkimg  # noqa: E402
from test_test4 import WANT, config  # noqa: E402

T6 = os.path.join(ROOT, "out", "test6")
T7 = os.path.join(ROOT, "out", "test7")
CFG6 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test6")
CFG7 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test7")
DTC = os.path.join(ROOT, "build", "kernel-obj", "scripts", "dtc", "dtc")
VMLINUX = os.path.join(ROOT, "build", "kernel-obj", "vmlinux")
ARC = os.path.join(ROOT, "src", "linux-6.18.66", "drivers", "net", "ethernet", "arc")


# Text of a repo file, given as path parts.
def read(*p):
    with open(os.path.join(ROOT, *p)) as f:
        return f.read()


# Text of the one kernel patch whose file name starts with prefix.
def patch(prefix):
    names = [n for n in os.listdir(os.path.join(ROOT, "kernel", "patches")) if n.startswith(prefix)]
    assert len(names) == 1, names
    return read("kernel", "patches", names[0])


def added(p):
    """only the lines a patch adds, without the leading '+'"""
    return "\n".join(l[1:] for l in p.splitlines() if l.startswith("+") and not l.startswith("+++"))


def func(src, head):
    """the text of one C function, from its head to the closing brace"""
    f = src[src.index(head):]
    return f[:f.index("\n}\n") + 3]


# The committed test-7 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG7), "test-7 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_test4_checklist_still_holds(self):
        c = config(CFG7)
        want = dict(WANT, CONFIG_LOCALVERSION='"-kiui-test7"')
        for sym, v in want.items():
            with self.subTest(sym=sym):
                self.assertEqual(c.get(sym), v)

    def test_only_the_release_changed(self):
        a, b = config(CFG6), config(CFG7)
        changed = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
        self.assertEqual(changed, {"CONFIG_LOCALVERSION"})
        # what the new code needs was already there
        for s in ("CONFIG_SRAM", "CONFIG_GENERIC_ALLOCATOR", "CONFIG_MFD_SYSCON",
                  "CONFIG_EMAC_ROCKCHIP", "CONFIG_ARC_EMAC_CORE", "CONFIG_DYNAMIC_DEBUG"):
            self.assertEqual(b.get(s), "y", s)


# Kernel patches 0012 (EMAC underflow) and 0013 (bus QoS).
class TestPatches(unittest.TestCase):
    def test_order_and_count(self):
        # test 7 = 0001..0013; later tests add patches after them (test_test8.py)
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:13], ["%04d" % i for i in range(1, 14)])

    def test_0012_core(self):
        p = patch("0012-")
        self.assertTrue(p.startswith("--- a/drivers/net/ethernet/arc/emac.h\n+++ b/drivers/net/ethernet/arc/emac.h\n"))
        self.assertIn("--- a/drivers/net/ethernet/arc/emac_main.c\n", p)
        a = added(p)
        for name in ("tx_uflo_retried", "tx_uflo_lost", "tx_uflo_alone", "tx_retry_ok",
                     "tx_sram_frames", "tx_sram_fallback", "tx_err_len_min", "tx_err_len_max",
                     "tx_ok_len_max", "tx-retry", "tx-sram"):
            self.assertIn('"%s",' % name, a, name)
        self.assertIn("module_param(pollrate, uint, 0644);", a)
        self.assertIn('of_gen_pool_get(priv->dev->of_node, "kiui,tx-sram", 0);', a)
        self.assertIn("#define ARC_EMAC_SRAM_SLOTS\t16", a)
        self.assertIn("#define ARC_EMAC_TX_RETRIES\t3", a)

    @unittest.skipUnless(os.path.exists(os.path.join(ARC, "emac_main.c")), "patched source not present")
    def test_0012_logic_on_source(self):
        with open(os.path.join(ARC, "emac_main.c")) as f:
            c = f.read()
        # stat names and values stay in step
        names = c[c.index("static const char arc_emac_stat_names"):c.index("static const char arc_emac_flag_names")]
        n_names = len(re.findall(r'^\t"[a-z0-9_]+",$', names, re.M))
        vals = func(c, "static void arc_emac_get_ethtool_stats")
        n_loops = vals.count("for (i = 0; i < ARC_EMAC_LEN_BUCKETS; i++)")
        n_vals = vals.count("data[n++] =") - n_loops + n_loops * 5
        self.assertEqual(n_names, n_vals)
        # flag bits: 0 tx-bounce, 1 tx-retry, 2 tx-sram; glue flags shift by 3
        flags = c[c.index("static const char arc_emac_flag_names"):]
        flags = flags[:flags.index("};")]
        self.assertEqual(re.findall(r'"([a-z0-9-]+)"', flags), ["tx-bounce", "tx-retry", "tx-sram"])
        # one posting path for xmit and the UFLO re-send
        tx = func(c, "static netdev_tx_t arc_emac_tx(")
        self.assertIn("if (!arc_emac_post(ndev, skb, 0))", tx)
        self.assertNotIn("dma_map_single", tx)
        self.assertIn("if (!arc_emac_tx_room(priv)) {", tx)
        clean = func(c, "static void arc_emac_tx_clean(")
        # re-send only UFLO-only frames, a bounded number of times, under the TX lock
        self.assertIn("!(info & (DROP | DEFR | LTCL)) &&", clean)
        self.assertIn("tx_buff->retries < ARC_EMAC_TX_RETRIES", clean)
        lk = clean.index("netif_tx_lock(ndev);")
        self.assertLess(lk, clean.index("arc_emac_post(ndev, skb, retries)"))
        self.assertLess(clean.index("arc_emac_post(ndev, skb, retries)"), clean.index("netif_tx_unlock(ndev);"))
        # a re-sent skb is not freed in the loop
        self.assertIn("if (!resent)\n\t\t\tdev_consume_skb_irq(skb);", clean)
        # wake on the SRAM-aware room, after the re-sends
        self.assertLess(clean.index("netif_tx_unlock(ndev);"),
                        clean.index("if (netif_queue_stopped(ndev) && arc_emac_tx_room(priv))"))
        # SRAM copies are never unmapped; all unmaps go through the helper
        self.assertIn("if (dma_unmap_len(tx_buff, len))", func(c, "static void arc_emac_tx_unmap("))
        self.assertEqual(c.count("dma_unmap_single(dev, dma_unmap_addr(tx_buff, addr)"), 1)
        post = func(c, "static bool arc_emac_post(")
        self.assertIn("if (in_flight < ARC_EMAC_SRAM_SLOTS - 1) {", post)
        self.assertIn("(i % ARC_EMAC_SRAM_SLOTS) *", post)
        self.assertIn("dma_unmap_len_set(tx_buff, len, 0);", post)
        # data before info, info before the skb pointer (upstream order)
        self.assertLess(post.index("priv->txbd[i].data ="), post.index("priv->txbd[i].info ="))
        self.assertLess(post.index("priv->txbd[i].info ="), post.index("tx_buff->skb = skb;"))
        # poll rate: upstream value unless the parameter is set, also at open
        self.assertEqual(c.count("arc_reg_set(priv, R_POLLRATE, pollrate ?: priv->pollrate_default);"), 2)

    def test_sram_slot_arithmetic(self):
        tx_bd_num, slots, size = 128, 16, 1536
        self.assertEqual(tx_bd_num % slots, 0)       # BD i -> slot i % 16 stays unique
        self.assertEqual(slots * size, 0x6000)       # = the DT partition
        # at most slots - 1 frames in flight: consecutive BD indices never share a slot
        for start in range(tx_bd_num):
            idx = [(start + k) % tx_bd_num for k in range(slots - 1)]
            self.assertEqual(len({i % slots for i in idx}), slots - 1)

    def test_0013_glue(self):
        p = patch("0013-")
        self.assertTrue(p.startswith("--- a/drivers/net/ethernet/arc/emac_rockchip.c\n"))
        a = added(p)
        # vendor rk30_map_io(): offsets in the 0x10128000 window, priority +0x8
        for off in ("0x1000,\t/* DMAC */", "0x2000,\t/* CPU0 */", "0x2080,\t/* CPU1R */",
                    "0x2100,\t/* CPU1W */", "0x4000,\t/* PERI: EMAC, USB, SD/eMMC, NAND */"):
            self.assertIn(off, a)
        self.assertIn("#define RK3188_QOS_PRIORITY\t0x8", a)
        self.assertIn("#define RK3188_MSCH_READLATENCY\t0x0014", a)
        self.assertIn("static int qos_peri = 0xa;", a)
        self.assertIn("static int qos_cpu;", a)
        self.assertIn("static int msch_readlatency = 0x3f;", a)
        self.assertIn('"vendor-qos",', a)
        self.assertIn('syscon_regmap_lookup_by_phandle_optional(dev->of_node,\n'
                      '\t\t\t\t\t\t\t     "kiui,cpu-axi-bus");', a)
        # never the GPU/VPU/LCDC QoS blocks (power domains mainline may switch off)
        code = "\n".join(l for l in a.splitlines() if not l.lstrip().startswith(("*", "/*")))
        for off in ("0x5000", "0x6000", "0x7000", "0x7180"):
            self.assertNotIn(off, code)
        # vendor value 0xa = low 2 | high 2 << 2 (CPU_AXI_SET_QOS_PRIORITY(2, 2, PERI))
        self.assertEqual(2 | 2 << 2, 0xa)

    @unittest.skipUnless(os.path.exists(os.path.join(ARC, "emac_rockchip.c")), "patched source not present")
    def test_0013_stats_in_step(self):
        with open(os.path.join(ARC, "emac_rockchip.c")) as f:
            c = f.read()
        names = c[c.index("static const char emac_rockchip_stat_names"):]
        names = names[:names.index("};")]
        n_names = len(re.findall(r'^\t"[a-z0-9_]+",$', names, re.M))
        vals = func(c, "static void emac_rockchip_get_stats(")
        idx = sorted({int(i) for i in re.findall(r"data\[(\d+)\] =", vals)})
        self.assertEqual(idx, list(range(n_names)))
        fl = c[c.index("static const char emac_rockchip_flag_names"):]
        fl = fl[:fl.index("};")]
        self.assertEqual(re.findall(r'"([a-z0-9-]+)"', fl), ["vendor-io-con3", "vendor-qos"])
        # QoS is optional: a missing syscon never fails the probe
        probe = func(c, "static int emac_rockchip_probe(")
        q = probe[probe.index('"kiui,cpu-axi-bus");'):probe.index("priv->emac.n_glue_stats =")]
        self.assertNotIn("goto ", q)
        self.assertIn("err = 0;", q)


def dts_tree(text):
    """{node path: {property: value}} of a `dtc -O dts` dump"""
    tree, stack = {}, []

    def path():
        return "/" + "/".join(stack[1:])    # stack[0] is the root "/"
    for raw in text.splitlines():
        l = raw.strip()
        if not l or l.startswith("/dts-v1/") or l.startswith("/memreserve/"):
            continue
        if l.endswith("{"):
            name = l[:-1].strip()
            name = name.split(":")[-1].strip()
            stack.append(name)
            tree.setdefault(path(), {})
        elif l == "};":
            stack.pop()
        else:
            k, _, v = l.rstrip(";").partition(" = ")
            tree[path()][k.strip()] = v
    return tree


# The bus syscon and SRAM pool added to the device tree.
class TestDT(unittest.TestCase):
    @unittest.skipUnless(os.path.isdir(ARC), "kernel source not fetched")
    def test_source(self):
        d = read("kernel", "dts", "rk3188-kiui-box.dtsi")
        self.assertIn('cpu_axi_bus: syscon@10128000 {\n\t\tcompatible = "kiui,rk3188-cpu-axi-bus", "syscon";\n'
                      "\t\treg = <0x10128000 0x5000>;", d)
        # ends exactly where rk3xxx.dtsi's qos_gpu starts: no overlap
        self.assertEqual(0x10128000 + 0x5000, 0x1012d000)
        self.assertIn("qos_gpu: qos@1012d000", read("src", "linux-6.18.66", "arch", "arm", "boot", "dts",
                                                   "rockchip", "rk3xxx.dtsi"))
        self.assertIn("emac_tx_sram: emac-tx-sram@1000 {\n\t\treg = <0x1000 0x6000>;\n\t\tpool;", d)
        self.assertGreater(0x1000, 0x50)              # after the SMP trampoline (0x0-0x50)
        self.assertLessEqual(0x1000 + 0x6000, 0x8000)  # inside the 32 KiB SRAM
        emac = d[d.index("&emac {"):]
        emac = emac[:emac.index("\n};\n")]
        self.assertIn("kiui,cpu-axi-bus = <&cpu_axi_bus>;", emac)
        self.assertIn("kiui,tx-sram = <&emac_tx_sram>;", emac)

    @unittest.skipUnless(os.path.isdir(T7) and os.path.isdir(T6) and os.access(DTC, os.X_OK),
                         "test-6/7 DTBs not built")
    def test_compiled_only_the_test7_additions(self):
        def tree(path):
            return dts_tree(subprocess.run([DTC, "-I", "dtb", "-O", "dts", "-q", path],
                                           capture_output=True, text=True, check=True).stdout)
        for n in range(4):
            with self.subTest(uart=n):
                name = "rk3188-kiui-box-uart%d.dtb" % n
                t6, t7 = tree(os.path.join(T6, "dtb", name)), tree(os.path.join(T7, "dtb", name))
                new = set(t7) - set(t6)
                self.assertEqual(set(t6) - set(t7), set())
                self.assertEqual(new, {"/syscon@10128000", "/sram@10080000/emac-tx-sram@1000"})
                self.assertEqual(t7["/syscon@10128000"]["reg"], "<0x10128000 0x5000>")
                self.assertEqual(t7["/sram@10080000/emac-tx-sram@1000"]["reg"], "<0x1000 0x6000>")
                for path in t6:
                    p6, p7 = t6[path], t7[path]
                    extra = set(p7) - set(p6)
                    if path == "/ethernet@10204000":
                        self.assertEqual(extra, {"kiui,cpu-axi-bus", "kiui,tx-sram"})
                    else:
                        self.assertEqual(extra, set(), path)
                    self.assertEqual(set(p6) - set(p7), set(), path)
                    for k in p6:
                        if p6[k] != p7[k]:
                            # only renumbered phandles: same shape, same length
                            self.assertTrue(p6[k].startswith("<") and p7[k].startswith("<"), (path, k))
                            self.assertEqual(len(p6[k].split()), len(p7[k].split()), (path, k))


# diag qos and the test-7 version strings.
class TestInitramfs(unittest.TestCase):
    def test_diag_qos(self):
        d = read("initramfs", "diag")
        q = d[d.index("qos() {"):]
        q = q[:q.index("\n}\n")]
        self.assertIn("AXI=0x10128000", d)
        for m in ("DMAC:0x1000", "CPU0:0x2000", "CPU1R:0x2080", "CPU1W:0x2100", "PERI:0x4000"):
            self.assertIn(m, q)
        # read only: devmem only through rd/show (address + width)
        self.assertNotIn("devmem", q)
        self.assertNotRegex(q, r"0x[57][01]?[08]0")      # no GPU/LCDC QoS
        self.assertIn("qos) qos ;;", d)
        self.assertIn("all) eth; usb; sys; boot; qos ;;", d)
        self.assertIn('echo "usage: diag [eth|usb|sys|boot|qos|all]"', d)
        r = subprocess.run(["sh", "-n", os.path.join(ROOT, "initramfs", "diag")])
        self.assertEqual(r.returncode, 0)

    def test_os_release(self):
        # test 7 or a later build (test_test8.py pins the current one)
        o = read("initramfs", "os-release")
        m = re.search(r'VERSION="test(\d+)', o)
        self.assertGreaterEqual(int(m.group(1)), 7)
        # HOME_URL is filled in at build time (local.env), see tools/make-initramfs.sh
        self.assertIn('HOME_URL="@HOME_URL@"', o)

    def test_qemu_tag(self):
        # test 7 or a later build (test_test8.py pins the current one)
        m = re.search(r'TAG = "kiui-test(\d+)"', read("tools", "qemu-smoke.py"))
        self.assertGreaterEqual(int(m.group(1)), 7)
        m = re.search(r'CONFIG_LOCALVERSION="-kiui-test(\d+)-qemu"', read("kernel", "qemu-virt.config"))
        self.assertGreaterEqual(int(m.group(1)), 7)
        self.assertIn('lines[:5] == ["10", "0", "63", "0", "end"]', read("tools", "qemu-smoke.py"))


# Strings that must be in the built vmlinux (skipped without a build of this release).
@unittest.skipUnless(os.path.exists(VMLINUX), "kernel not built")
class TestVmlinux(unittest.TestCase):
    def test_strings(self):
        with open(VMLINUX, "rb") as f:
            data = f.read()
        if b"kiui-test7" not in data:
            self.skipTest("build/kernel-obj holds another release")
        for s in (b"vendor-qos", b"tx-retry", b"tx-sram", b"kiui,cpu-axi-bus", b"kiui,tx-sram",
                  b"tx_uflo_retried", b"qos_peri_prio", b"msch_readlatency"):
            self.assertIn(s, data, s)


# The built out/test7 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T7), "out/test7 not built yet")
class TestTest7Images(unittest.TestCase):
    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T7, "plan-b", "boot-planB-uart%d.img" % n)
                with open(p, "rb") as f:
                    data = f.read()
                self.assertEqual(len(data), 16 * 1024 * 1024)
                _, img = rkimg.parse_android(data)
                with open(os.path.join(T7, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    self.assertTrue(img["kernel"].endswith(f.read()))
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_release_string(self):
        self.assertIn("6.18.66-kiui-test7", read("out", "test7", "VERSION.txt"))

    def test_older_outputs_untouched_in_sums(self):
        sums = read("out", "SHA256SUMS")
        for line in ("b9c67381c4510170e19e50a39c44da9190b1db123e8c9b3a9e05979cb35d3175  test5/plan-b/boot-planB-uart2.img",
                     "544ac057d6253db4d17262be4d66934318b2beb7fc063fed337153ac05592a47  test6/plan-b/boot-planB-uart2.img",
                     "138c50f52a650fbd3d9c72f719f624c6e88fe51069868acccc443c9c84c2e929  test6/plan-b/boot-planB-uart0.img",
                     "dac43c734205cdd5e107e1f5def8a857d4bad2cf422c55a719f92387c98ebbb1  test6/plan-b/boot-planB-uart1.img",
                     "12cdd5325a24c9815c8bef2c6aec1b003de7f43618863fb5bee0d802c6042286  test6/plan-b/boot-planB-uart3.img"):
            self.assertIn(line + "\n", sums)
        self.assertEqual(len(glob.glob(os.path.join(T7, "plan-b", "*.img"))), 4)
        for n in range(4):
            self.assertIn("  test7/plan-b/boot-planB-uart%d.img\n" % n, sums)


# The host tools this test added or changed never write to the box.
class TestToolsNeverFlash(unittest.TestCase):
    def test_changed_tools(self):
        for t in (("tools", "qemu-smoke.py"), ("initramfs", "diag")):
            code = read(*t)
            self.assertNotRegex(code, r"rkflashtool|\badb\b|\bsudo\b|\bdd\b", t)


if __name__ == "__main__":
    unittest.main()
