#!/usr/bin/env bash
# Add an ssh PUBLIC key to /root/.ssh/authorized_keys inside
# build/rootfs/rootfs.img WITHOUT root (debugfs edits the image file directly).
# Run it BEFORE writing the image to the USB stick. It changes the image's
# sha256: re-run "tools/build-rootfs.sh check" afterwards to refresh it.
#
#   tools/rootfs-add-key.sh ~/.ssh/id_ed25519.pub [path/to/rootfs.img]
#
# Refuses anything that does not look like a single-line public key, and any
# file whose name does not end in .pub (so a private key is never copied).
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
KEY=${1:?usage: $0 <file.pub> [rootfs.img]}
IMG=${2:-$REPO/build/rootfs/rootfs.img}
DEBUGFS=/usr/sbin/debugfs

case "$KEY" in *.pub) ;; *) echo "refusing $KEY: not a .pub file"; exit 1 ;; esac
[ -f "$IMG" ] || { echo "no image $IMG"; exit 1; }
if grep -q "PRIVATE KEY" "$KEY"; then echo "refusing $KEY: contains a private key"; exit 1; fi
[ "$(grep -c . "$KEY")" = 1 ] || { echo "refusing $KEY: expected exactly one line"; exit 1; }
grep -qE '^(ssh-(ed25519|rsa)|ecdsa-sha2-nistp(256|384|521)|sk-(ssh-ed25519|ecdsa-sha2-nistp256)@openssh.com) [A-Za-z0-9+/=]+( .*)?$' "$KEY" \
	|| { echo "refusing $KEY: not an OpenSSH public key line"; exit 1; }

TMP=$(mktemp -d "$REPO/build/addkey.XXXXXX")
trap 'rm -rf "$TMP"' EXIT
# current authorized_keys (if any) + the new key, without duplicates
"$DEBUGFS" -R "dump /root/.ssh/authorized_keys $TMP/old" "$IMG" >/dev/null 2>&1 || true
touch "$TMP/old"
cat "$TMP/old" "$KEY" | awk 'NF && !seen[$0]++' > "$TMP/authorized_keys"

{
	echo "mkdir /root/.ssh"
	echo "set_inode_field /root/.ssh mode 040700"
	echo "set_inode_field /root/.ssh uid 0"
	echo "set_inode_field /root/.ssh gid 0"
	echo "rm /root/.ssh/authorized_keys"
	echo "write $TMP/authorized_keys /root/.ssh/authorized_keys"
	echo "set_inode_field /root/.ssh/authorized_keys mode 0100600"
	echo "set_inode_field /root/.ssh/authorized_keys uid 0"
	echo "set_inode_field /root/.ssh/authorized_keys gid 0"
} > "$TMP/cmds"
"$DEBUGFS" -w -f "$TMP/cmds" "$IMG" 2>&1 | grep -v -E '^debugfs|^$|File not found by ext2_lookup|already exists' || true

echo "now in the image:"
"$DEBUGFS" -R "stat /root/.ssh/authorized_keys" "$IMG" 2>/dev/null | grep -E "Mode|User"
"$DEBUGFS" -R "cat /root/.ssh/authorized_keys" "$IMG" 2>/dev/null | cut -c1-60
/usr/sbin/e2fsck -fn "$IMG" >/dev/null && echo "e2fsck -fn: clean"
echo "re-run: tools/build-rootfs.sh check   (new sha256)"
