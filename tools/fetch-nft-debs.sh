#!/usr/bin/env bash
# Download Debian 13 (trixie) armhf nftables and its libraries for the QEMU
# smoke test (tools/qemu-smoke.py nft). Rootless apt with its own state under
# build/qemu/apt: apt checks InRelease against the Debian archive keyring of
# the image (build/rootfs/tree/usr/share/keyrings) and every .deb against
# the signed index. Nothing is installed on the laptop.
# Output: build/qemu/nft/*.deb + ruleset.nft (the default-deny example).
set -euo pipefail
source "$(dirname "$0")/env.sh"

A=$REPO/build/qemu/apt
OUTD=$REPO/build/qemu/nft
KEYRING=$REPO/build/rootfs/tree/usr/share/keyrings/debian-archive-keyring.gpg
[ -s "$KEYRING" ] || { echo "no $KEYRING (build the rootfs first)"; exit 1; }
mkdir -p "$A/state/lists/partial" "$A/cache/archives/partial" "$A/etc/preferences.d" "$OUTD"
: > "$A/state/status"
cat > "$A/sources.list" <<EOF
deb [arch=armhf signed-by=$KEYRING] http://deb.debian.org/debian trixie main
deb [arch=armhf signed-by=$KEYRING] http://deb.debian.org/debian trixie-updates main
deb [arch=armhf signed-by=$KEYRING] http://security.debian.org/debian-security trixie-security main
EOF
APT=(apt-get -q -o "Dir::State=$A/state" -o "Dir::State::status=$A/state/status"
     -o "Dir::Cache=$A/cache" -o "Dir::Etc::sourcelist=$A/sources.list"
     -o "Dir::Etc::sourceparts=-" -o "Dir::Etc::preferencesparts=$A/etc/preferences.d"
     -o "APT::Architecture=armhf" -o "APT::Architectures::=armhf"
     -o "Debug::NoLocking=1" -o "APT::Sandbox::User=$(id -un)")
"${APT[@]}" update
cd "$OUTD"
"${APT[@]}" download nftables libnftables1 libnftnl11 libjansson4 libmnl0 libxtables12 libedit2 libgmp10 libbsd0 libmd0
sha256sum ./*.deb

cat > ruleset.nft <<'EOF'
#!/usr/sbin/nft -f
# Default-deny example for the RK3188 NAS (inet = IPv4 + IPv6).
# Allows: loopback, established/related, ICMP/ICMPv6 (rate limited),
# ssh from the LAN and the USB gadget link, samba from the LAN.
flush ruleset

table inet filter {
	chain input {
		type filter hook input priority filter; policy drop;
		iif "lo" accept
		ct state established,related accept
		ct state invalid counter drop
		meta l4proto icmp limit rate 10/second accept
		meta l4proto ipv6-icmp limit rate 10/second accept
		ip saddr { 192.168.1.0/24, 192.168.7.0/24 } tcp dport 22 ct state new accept
		ip saddr 192.168.1.0/24 tcp dport { 139, 445 } ct state new accept
		limit rate 5/minute log prefix "nft-drop: " level info
		meta l4proto tcp counter reject with tcp reset
		counter reject with icmpx type admin-prohibited
	}
	chain forward {
		type filter hook forward priority filter; policy drop;
	}
	chain output {
		type filter hook output priority filter; policy accept;
	}
}
EOF
echo "nft debs + ruleset in $OUTD"
