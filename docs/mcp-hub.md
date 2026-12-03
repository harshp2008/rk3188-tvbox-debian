# The box as an always-on MCP hub

The box runs the hub role of [mcp-gateway](https://github.com/harshp2008/mcp-gateway): one public MCP
endpoint (OAuth, Tailscale Funnel) that fronts the owner's laptops. When a laptop is off, its tools stay listed
and calls answer "Device X is offline (last seen …)" instead of a connection error. Nothing runs on a laptop that
is off. Done on test 21 (2026-12-03). Record: `experiments/2026-12-04_1500_mcp-hub-on-box.md`. Needs Tailscale
first: `tailscale.md`.

Placeholders: `<box-lan-ip>`, `<box>.<tailnet>.ts.net` (the box's tailnet name, which is also its public Funnel
name), `<uid>` (`id -u mcpgw`).

## What the hub can and cannot reach

| | |
|---|---|
| can | the MCP servers of the paired laptops (terminal, WhatsApp, maps, …), each through that laptop's own gateway, its own dcg and its own approval rules |
| cannot | **anything on the box itself**: the hub has no backends of its own (`backends: {}`), so there is no shell, no file access, no tool that runs on the box. Its only own tool is `gateway_status` |
| cannot | a laptop that is off, asleep or offline: the hub says so and runs nothing |
| exposed publicly (Funnel, port 443) | only `/mcp`, `/token`, `/register`, `/authorize`, `/.well-known`, `/icon.png`, `/favicon.ico`; everything else answers 404 |
| tailnet only (port 8766) | `/mcp`, `/healthz`, `/join`, `/pair`, `/device`, `/approvals` (bearer tokens) |
| LAN | nothing new: the hub listens on `127.0.0.1:8765` only; Funnel and `serve` traffic arrive through tailscaled, not through a kernel port. The nftables ruleset is unchanged |

## Pieces on the box (32-bit ARM)

| piece | on the box? |
|---|---|
| `mcpproxyd` (Go, patched mcpproxy) | yes: cross-compiled on a laptop (`GOOS=linux GOARCH=arm GOARM=7 CGO_ENABLED=0`, static, ≈ 24 MB), 14–27 MiB of RAM |
| `mcp-gateway` CLI (Python, stdlib only) | yes: Debian's python3 |
| Go toolchain, git | not needed (prebuilt binary, `MCPGW_PROXYD=`) |
| dcg | no armv7 build; not needed: the hub has no terminal (dcg runs on each laptop) |
| open-terminal, Node backends, WhatsApp, Figma | no: they stay on the laptops |
| approval popups (`approver.py`, zenity) | no screen on the box: they run on the owner's PC (remote approver, below) |
| curl | `apt install curl` (the installer's health check) |

## Install (summary; the gateway repo's README has the generic steps)

1. On the box, as root: `useradd --system --create-home --home-dir /var/lib/mcpgw --shell /usr/sbin/nologin mcpgw`,
   `loginctl enable-linger mcpgw` (its user services start at boot, nobody logs in).
2. Limits for the whole user, set by root (the hub cannot raise them):
   `rootfs/overlay/etc/systemd/system/user-<uid>.slice.d/50-mcpgw-limits.conf` (MemoryHigh 192M, MemoryMax 256M,
   TasksMax 256, CPUWeight 50); apply now with `systemctl set-property --runtime user-<uid>.slice …`.
3. Copy the gateway repo and the armv7 `mcpproxyd` to the box, then as `mcpgw`
   (`runuser -u mcpgw -- env XDG_RUNTIME_DIR=/run/user/<uid> …`):
   `MCPGW_PROXYD=… MCPGW_TAILNET_URL=https://<box>.<tailnet>.ts.net:8766 ./install.sh --role hub --name rk3188-box --no-backends --no-desktop --no-funnel --yes --url https://<box>.<tailnet>.ts.net`.
   The gateway then runs as the `mcpgw` user service `mcp-gateway.service` (`Restart=always`, starts at boot).
4. As root, once (tailscaled keeps it across reboots; `mcpgw` is not made a Tailscale operator, which would let it
   change any Tailscale setting):
   ```bash
   for p in /mcp /healthz /join /pair /device /approvals; do
     tailscale serve --bg --https=8766 --set-path=$p http://127.0.0.1:8765$p; done
   for p in /mcp /token /register /authorize /.well-known /icon.png /favicon.ico; do
     tailscale funnel --bg --https=443 --set-path=$p http://127.0.0.1:8765$p; done
   ```
   Funnel needs the `funnel` node attribute in the tailnet policy. A default tailnet grants it to members
   (`tailscale status --json` → `Self.Capabilities` lists `funnel`); then no admin-console click is needed.
   The first HTTPS certificate takes ≈ 35 s to issue (tailscaled log `cert(…): got cert`).
5. Tailnet names on the box: Tailscale runs with `--accept-dns=false`, so `<laptop>.<tailnet>.ts.net` would go to
   public DNS and, for a laptop with Funnel, return its public Funnel address (pairing then fails with "the hub
   cannot reach the device … context deadline exceeded"). `rk3188-tailnet-hosts` (+ `.service`, `.timer`, in
   `rootfs/overlay/`) keeps a marked block in `/etc/hosts` with every tailnet device's IPv4 from
   `tailscale status --json` (first run 2 min after boot, then every 5 min). Everything else still goes to your
   own DNS server.
6. Approvals on your PC: `ssh root@<box-lan-ip> 'runuser -u mcpgw -- … mcp-gateway approver export --remote' | mcp-gateway approver remote add --label "RK3188-BOX (hub)"`
   (the token goes from the box straight into a 600-mode file on the PC, never on screen). This also disables the
   box's own popup service.
7. Pair each laptop: on the box `mcp-gateway pair` (prints a one-time code, 10 min), on the laptop
   `mcp-gateway join https://<box>.<tailnet>.ts.net:8766 <CODE> --name main-laptop --label "Main laptop"`.

## The approval gate with the hub on the box

* New app sign-in (OAuth `/authorize`) and every new MCP session of a client that is not trusted create a question
  in the **hub's** queue. The remote approver on your PC polls it over the tailnet (`/approvals` on port 8766,
  approvals token) and shows the popup there ("RK3188-BOX (hub): …"). "Approve & trust" is recorded on the hub
  (`POST /approvals/<id>/trust`, same rules as the local approver).
* Calls on a laptop still go through that laptop's own gateway: its dcg filter and its own approval rules apply;
  the hub's access to it was approved once, at `join`.
* With **your PC off or logged out**, the remote approver stops polling, the hub's heartbeat expires after 20 s, and
  every request that needs a click is refused at once ("approval service not running …"): **fail closed**. Clients
  you already trusted still get in, and then get "Device … is offline" for laptops that are off. Nothing runs
  anywhere without a laptop that is on.

## Undo

As `mcpgw`: `mcp-gateway uninstall`. As root: the `tailscale serve`/`funnel … off` lines for the same paths,
`loginctl disable-linger mcpgw`, `userdel -r mcpgw`, remove the slice drop-in and the `rk3188-tailnet-hosts`
files (`systemctl disable --now rk3188-tailnet-hosts.timer`; the `/etc/hosts` block can stay or be deleted).
On each laptop: `mcp-gateway role standalone`, and on the PC `mcp-gateway approver remote remove rk3188-box`.
