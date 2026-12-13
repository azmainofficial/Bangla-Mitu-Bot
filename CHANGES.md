# Piku Apa — System & Build Change Log

## 2026-12-13 — Phase 1: Access and Safety

- Installed ED25519 SSH public key for passwordless SSH access to `azmain@192.168.1.108`.
- Verified passwordless SSH reconnection (`BatchMode=yes`).
- Backed up existing system configs as `*.bak-20261213`:
  - `/boot/firmware/config.txt.bak-20261213`
  - `/etc/asound.conf.bak-20261213`
  - `/etc/systemd/system/piku.service.bak-20261213`
  - `/etc/X11/xorg.conf.d/99-piscreen.conf.bak-20261213`
- Stopped legacy `piku.service` and archived previous `~/piku` to `~/backups/20261213/piku_legacy`.
- Initialized fresh Git repository in `~/piku` authored as `azmainofficial`.

### System Baseline
```text
Linux azmain 6.8.0-1068-raspi #72-Ubuntu SMP PREEMPT_DYNAMIC Sat Oct 31 01:15:25 UTC 2026 aarch64 aarch64 aarch64 GNU/Linux

               total        used        free      shared  buff/cache   available
Mem:           7.6Gi       505Mi       6.9Gi       3.6Mi       494Mi       7.1Gi
Swap:             0B          0B          0B

Filesystem      Size  Used Avail Use% Mounted on
/dev/mmcblk0p2   29G  4.0G   24G  15% /
/dev/mmcblk0p1  505M  188M  317M  38% /boot/firmware
```
