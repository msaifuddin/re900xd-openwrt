# Releasing a new OpenWrt version

New OpenWrt releases are built by
[`.github/workflows/build.yml`](../.github/workflows/build.yml) and published as
**pre-releases**. A pre-release becomes the latest release only after it has
run on an RE900XD. This page describes the whole cycle.

## 1. What runs automatically

Every Monday at 03:00 UTC the workflow:

1. finds OpenWrt's newest stable tag (`vYY.MM.N` of any series; release
   candidates are skipped);
2. stops if this repository already has a release named `<tag>-1`;
3. otherwise clones that tag, applies [`patches/`](../patches/), builds with
   [`config/re900xd.diffconfig`](../config/re900xd.diffconfig) and creates the
   web-upload image from the official TP-Link firmware (SHA-256 pinned);
4. checks the upload container and that `uboot` (volume 0) matches TP-Link's;
5. publishes `<tag>-1` as a **pre-release** with
   `openwrt-<version>-tplink_re900xd-luci-web-install.bin`,
   `openwrt-<version>-tplink_re900xd-sysupgrade.bin` and `SHA256SUMS`.

The build takes about 2 hours. The
[latest release](https://github.com/msaifuddin/re900xd-openwrt/releases/latest)
link used by [INSTALL.md](../INSTALL.md) skips pre-releases, so it keeps
pointing at the last tested release until step 3 below.

## 2. Getting notified

- **A failed run** sends an email to the account that last changed the
  workflow's schedule, if GitHub's Actions notifications are on
  (**Settings > Notifications > Actions**).
- **A new pre-release** notifies people who watch the repository with
  **Releases** selected (**Watch > Custom > Releases**). Otherwise check the
  [Releases](https://github.com/msaifuddin/re900xd-openwrt/releases) page.

## 3. Testing and promoting a pre-release

On an RE900XD that already runs OpenWrt from this repository:

1. LuCI, **System > Backup / Flash Firmware > Generate archive**: save the
   settings backup.
2. Download the pre-release's `...-sysupgrade.bin` and check it against
   `SHA256SUMS`.
3. Same LuCI page, **Flash new firmware image**: choose the file, keep
   **Keep settings** ticked, flash. Wi-Fi is down for about 3–5 minutes.
4. Check:
   - **Status > Overview** shows the new version;
   - both radios, and any guest network or VLAN, are up;
   - clients reconnect and LuCI opens.
5. On GitHub, open the release, **Edit**, untick **Set as a pre-release**, tick
   **Set as the latest release**, **Update release**.

A new major version (for example 25.12 to 26.xx) changes more than a point
release: kernel, defaults and sometimes how settings are migrated. Test it
more closely before promoting it.

## 4. If it goes wrong

| Problem | What to do |
|---|---|
| **The build fails** | Nothing is published. The run fails again every Monday until it is fixed. Usually OpenWrt changed a file the patch touches: refresh the patch (below), then start the workflow by hand. |
| **The pre-release misbehaves on the device** | Flash the previous release's `...-sysupgrade.bin` the same way to go back, or after a major-version change flash it without **Keep settings** and restore the backup from step 1. Delete the pre-release or leave it marked as one. |

### Refreshing the patch

```sh
git clone https://github.com/openwrt/openwrt.git && cd openwrt
git checkout vYY.MM.N
git am --3way /path/to/this/repo/patches/*.patch
# resolve conflicts, then: git add <files> && git am --continue
git format-patch -1 -o /path/to/this/repo/patches/
```

Remove the old file from `patches/` if the new one has a different name,
commit, and push. Build it as described in [building.md](building.md) to check
it locally first if possible.

## 5. Starting a build by hand

**Actions > Build release > Run workflow** has three options:

| Option | Effect |
|---|---|
| **version** | An OpenWrt tag such as `v25.12.7`. Empty means the newest stable release. |
| **force** | Rebuild even if `<tag>-1` already exists. This **replaces** that release and its files, including a tested one. |
| **dry_run** | Build and verify only. The files are kept as a workflow artifact for 14 days and nothing is published. |

## 6. Keeping the schedule alive

GitHub disables scheduled workflows in a public repository after 60 days
without repository activity, and sends an email before it does. To turn it back
on: **Actions > Build release > Enable workflow**. Any commit also resets the
60 days.
