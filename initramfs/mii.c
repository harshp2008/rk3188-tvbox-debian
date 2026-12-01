/*
 * mii - read/write Ethernet PHY (MII) registers from the busybox shell of the
 * KIUI-3188 test initramfs, through the standard SIOCGMIIPHY / SIOCGMIIREG /
 * SIOCSMIIREG ioctls of the network driver (arc_emac -> phy_mii_ioctl).
 *
 * Everything happens in RAM: a write lasts until the PHY is reset or the box
 * reboots. Nothing is stored anywhere.
 *
 *   mii [-i IF] [-p ADDR] dump                 page-0 registers 0..31, decoded
 *   mii [-i IF] [-p ADDR] r REG                read one register
 *   mii [-i IF] [-p ADDR] w REG VAL            write one register (prints old value)
 *   mii [-i IF] [-p ADDR] [-f] pr PAGE REG     read REG on a Realtek page
 *   mii [-i IF] [-p ADDR] [-f] pw PAGE REG VAL write REG on a Realtek page
 *   mii [-i IF] [-p ADDR] [-f] page7           RTL8201F page 7, registers 16..30
 *
 * Paged access writes the page-select register 31 (0x1f) and restores it to
 * the previous page afterwards (mainline drivers/net/phy/realtek: RTL8201F
 * .read_page/.write_page use register 0x1f). It is refused unless the PHY ID
 * is RTL8201F (0x001c 0xc816), because on other PHYs register 31 may mean
 * something else; -f overrides that check.
 *
 * Note: the kernel's network driver only accepts these ioctls while the
 * interface is UP ("ip link set eth0 up"); otherwise it returns EINVAL.
 *
 * Build: static, with the project toolchain (tools/build-debugkit.sh).
 */
#include <errno.h>
#include <net/if.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <unistd.h>
#include <linux/mii.h>
#include <linux/sockios.h>

#define RTL_PAGE_SEL 0x1f

static int sock = -1;
static struct ifreq ifr;
static int phy_addr = -1;

static struct mii_ioctl_data *mii_data(void)
{
	return (struct mii_ioctl_data *)&ifr.ifr_data;
}

static int mii_read(int reg, unsigned *val)
{
	struct mii_ioctl_data *m = mii_data();

	m->phy_id = (unsigned short)phy_addr;
	m->reg_num = (unsigned short)reg;
	if (ioctl(sock, SIOCGMIIREG, &ifr) < 0) {
		fprintf(stderr, "mii: read reg %d: %s\n", reg, strerror(errno));
		return -1;
	}
	*val = m->val_out;
	return 0;
}

static int mii_write(int reg, unsigned val)
{
	struct mii_ioctl_data *m = mii_data();

	m->phy_id = (unsigned short)phy_addr;
	m->reg_num = (unsigned short)reg;
	m->val_in = (unsigned short)val;
	if (ioctl(sock, SIOCSMIIREG, &ifr) < 0) {
		fprintf(stderr, "mii: write reg %d: %s\n", reg, strerror(errno));
		return -1;
	}
	return 0;
}

static long num(const char *s, long max, const char *what)
{
	char *end;
	long v;

	errno = 0;
	v = strtol(s, &end, 0);
	if (errno || *end || v < 0 || v > max) {
		fprintf(stderr, "mii: bad %s '%s' (0..%ld, decimal or 0x hex)\n", what, s, max);
		exit(2);
	}
	return v;
}

static void decode(int reg, unsigned v)
{
	switch (reg) {
	case MII_BMCR:
		printf("  BMCR:%s%s%s%s%s%s%s speed=%s duplex=%s",
		       v & BMCR_RESET ? " RESET" : "",
		       v & BMCR_LOOPBACK ? " LOOPBACK" : "",
		       v & BMCR_ANENABLE ? " ANEG-ON" : " ANEG-OFF",
		       v & BMCR_PDOWN ? " POWER-DOWN(!)" : "",
		       v & BMCR_ISOLATE ? " ISOLATE(!)" : "",
		       v & BMCR_ANRESTART ? " ANEG-RESTART" : "",
		       v & BMCR_CTST ? " COLLISION-TEST" : "",
		       v & BMCR_SPEED100 ? "100" : "10",
		       v & BMCR_FULLDPLX ? "full" : "half");
		break;
	case MII_BMSR:
		printf("  BMSR: link=%s aneg-complete=%s remote-fault=%s jabber=%s caps:%s%s%s%s",
		       v & BMSR_LSTATUS ? "UP" : "down",
		       v & BMSR_ANEGCOMPLETE ? "yes" : "no",
		       v & BMSR_RFAULT ? "YES" : "no",
		       v & BMSR_JCD ? "YES" : "no",
		       v & BMSR_100FULL ? " 100F" : "",
		       v & BMSR_100HALF ? " 100H" : "",
		       v & BMSR_10FULL ? " 10F" : "",
		       v & BMSR_10HALF ? " 10H" : "");
		break;
	case MII_PHYSID1:
		printf("  PHYSID1 (RTL8201F = 0x001c)");
		break;
	case MII_PHYSID2:
		printf("  PHYSID2 (RTL8201F = 0xc816)");
		break;
	case MII_ADVERTISE:
		printf("  ADVERTISE:%s%s%s%s",
		       v & ADVERTISE_100FULL ? " 100F" : "",
		       v & ADVERTISE_100HALF ? " 100H" : "",
		       v & ADVERTISE_10FULL ? " 10F" : "",
		       v & ADVERTISE_10HALF ? " 10H" : "");
		break;
	case MII_LPA:
		printf("  LPA (link partner):%s%s%s%s%s",
		       v ? "" : " nothing received",
		       v & LPA_100FULL ? " 100F" : "",
		       v & LPA_100HALF ? " 100H" : "",
		       v & LPA_10FULL ? " 10F" : "",
		       v & LPA_10HALF ? " 10H" : "");
		break;
	case MII_EXPANSION:
		printf("  ANER: partner-aneg-able=%s", v & EXPANSION_NWAY ? "yes" : "no");
		break;
	case RTL_PAGE_SEL:
		printf("  page select (Realtek; 0 = normal)");
		break;
	}
}

static int is_rtl8201f(void)
{
	unsigned id1, id2;

	if (mii_read(MII_PHYSID1, &id1) || mii_read(MII_PHYSID2, &id2))
		return 0;
	return id1 == 0x001c && id2 == 0xc816;
}

/* Run op on a page: save page, select, op, restore. Returns op's result. */
static int paged(int page, int reg, int write, unsigned wval, unsigned *rval)
{
	unsigned old;
	int ret;

	if (mii_read(RTL_PAGE_SEL, &old))
		return -1;
	if (mii_write(RTL_PAGE_SEL, (unsigned)page))
		return -1;
	ret = write ? mii_write(reg, wval) : mii_read(reg, rval);
	if (mii_write(RTL_PAGE_SEL, old)) {
		fprintf(stderr, "mii: WARNING: could not restore page %u; run 'mii w 31 0'\n", old);
		return -1;
	}
	return ret;
}

static void usage(void)
{
	fputs("usage: mii [-i IF] [-p ADDR] [-f] dump | r REG | w REG VAL |\n"
	      "           pr PAGE REG | pw PAGE REG VAL | page7\n"
	      "  numbers: decimal or 0x hex; IF defaults to eth0; ADDR from the driver\n"
	      "  the interface must be up (ip link set eth0 up)\n", stderr);
	exit(2);
}

int main(int argc, char **argv)
{
	const char *ifname = "eth0";
	int force = 0, opt;
	unsigned v;

	while ((opt = getopt(argc, argv, "i:p:fh")) != -1) {
		switch (opt) {
		case 'i': ifname = optarg; break;
		case 'p': phy_addr = (int)num(optarg, 31, "PHY address"); break;
		case 'f': force = 1; break;
		default: usage();
		}
	}
	argc -= optind;
	argv += optind;
	if (argc < 1)
		usage();
	if (strlen(ifname) >= IFNAMSIZ) {
		fprintf(stderr, "mii: interface name too long\n");
		return 2;
	}

	sock = socket(AF_INET, SOCK_DGRAM, 0);
	if (sock < 0) {
		perror("mii: socket");
		return 1;
	}
	memset(&ifr, 0, sizeof(ifr));
	strncpy(ifr.ifr_name, ifname, IFNAMSIZ - 1);
	if (ioctl(sock, SIOCGMIIPHY, &ifr) < 0) {
		fprintf(stderr, "mii: %s: SIOCGMIIPHY: %s%s\n", ifname, strerror(errno),
			errno == EINVAL ? " (is the interface up? ip link set eth0 up)" : "");
		return 1;
	}
	if (phy_addr < 0)
		phy_addr = mii_data()->phy_id;

	if (!strcmp(argv[0], "dump") && argc == 1) {
		printf("%s PHY address %d, page-0 registers (read only):\n", ifname, phy_addr);
		for (int r = 0; r < 32; r++) {
			if (mii_read(r, &v))
				return 1;
			printf("reg %2d (0x%02x) = 0x%04x", r, r, v);
			decode(r, v);
			putchar('\n');
		}
		return 0;
	}
	if (!strcmp(argv[0], "r") && argc == 2) {
		int r = (int)num(argv[1], 31, "register");

		if (mii_read(r, &v))
			return 1;
		printf("reg %d (0x%02x) = 0x%04x", r, r, v);
		decode(r, v);
		putchar('\n');
		return 0;
	}
	if (!strcmp(argv[0], "w") && argc == 3) {
		int r = (int)num(argv[1], 31, "register");
		unsigned nv = (unsigned)num(argv[2], 0xffff, "value");

		if (mii_read(r, &v))
			return 1;
		printf("reg %d (0x%02x): old 0x%04x -> new 0x%04x\n", r, r, v, nv);
		if (mii_write(r, nv) || mii_read(r, &v))
			return 1;
		printf("reg %d (0x%02x) now reads 0x%04x", r, r, v);
		decode(r, v);
		putchar('\n');
		return 0;
	}
	if (!strcmp(argv[0], "pr") || !strcmp(argv[0], "pw") || !strcmp(argv[0], "page7")) {
		if (!force && !is_rtl8201f()) {
			fprintf(stderr, "mii: PHY is not RTL8201F (0x001c 0xc816): paged access refused (-f overrides)\n");
			return 1;
		}
		if (!strcmp(argv[0], "page7") && argc == 1) {
			printf("%s PHY %d, RTL8201F page 7 registers 16..30 (page select restored):\n",
			       ifname, phy_addr);
			for (int r = 16; r < 31; r++) {
				if (paged(7, r, 0, 0, &v))
					return 1;
				printf("p7 reg %2d (0x%02x) = 0x%04x\n", r, r, v);
			}
			return 0;
		}
		if (!strcmp(argv[0], "pr") && argc == 3) {
			int pg = (int)num(argv[1], 255, "page"), r = (int)num(argv[2], 30, "register");

			if (paged(pg, r, 0, 0, &v))
				return 1;
			printf("page %d reg %d (0x%02x) = 0x%04x\n", pg, r, r, v);
			return 0;
		}
		if (!strcmp(argv[0], "pw") && argc == 4) {
			int pg = (int)num(argv[1], 255, "page"), r = (int)num(argv[2], 30, "register");
			unsigned nv = (unsigned)num(argv[3], 0xffff, "value");

			if (paged(pg, r, 0, 0, &v))
				return 1;
			printf("page %d reg %d (0x%02x): old 0x%04x -> new 0x%04x\n", pg, r, r, v, nv);
			if (paged(pg, r, 1, nv, NULL) || paged(pg, r, 0, 0, &v))
				return 1;
			printf("page %d reg %d (0x%02x) now reads 0x%04x\n", pg, r, r, v);
			return 0;
		}
	}
	usage();
	return 2;
}
