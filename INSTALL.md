# Installing OpenWrt on the TP-Link RE900XD V1

This guide takes you from the stock TP-Link firmware to a working OpenWrt
access point. You only need a computer with a network port (or a USB network
adapter) and a network cable. Allow about 30 minutes.

When you finish, the RE900XD works as a **wired access point**. It is plugged
into your router or switch with a cable, and it broadcasts your Wi-Fi. Using it
as a wireless repeater (no cable to the router) is possible in OpenWrt, but it
is not covered here and has not been tested.

> Read the whole guide once before starting. Never remove power while the
> firmware is being written.

## Contents

1. [Check your device](#1-check-your-device)
2. [Download and verify the file](#2-download-and-verify-the-file)
3. [Optional: save your stock settings](#3-optional-save-your-stock-settings)
4. [Upload OpenWrt through the TP-Link page](#4-upload-openwrt-through-the-tp-link-page)
5. [Connect to OpenWrt](#5-connect-to-openwrt)
6. [Set a password](#6-set-a-password)
7. [Set up Wi-Fi](#7-set-up-wi-fi)
8. [Turn it into an access point](#8-turn-it-into-an-access-point)
9. [Plug it into your network](#9-plug-it-into-your-network)
10. [Optional: guest network on a VLAN](#10-optional-guest-network-on-a-vlan)
11. [Going back to TP-Link firmware](#going-back-to-tp-link-firmware)
12. [Troubleshooting](#troubleshooting)
13. [Updating OpenWrt later](#updating-openwrt-later)

## 1. Check your device

1. The label under the extender must say **RE900XD** and **Ver: 1.0** (V1).
   Do **not** use this on an RE6000XD or any other model.
2. Log in to the extender's page, at `http://tplinkrepeater.net` or its IP
   address. Check the firmware version in the status or firmware-upgrade page.
   - `1.0.11 Build 20241230 rel.78718` is the tested version.
   - Other `1.0.x` versions are untested. The upgrade page will refuse the
     file if the stock firmware is `1.1` or higher.

## 2. Download and verify the file

Open the [latest release](https://github.com/msaifuddin/re900xd-openwrt/releases/latest).
It is the newest release that is not marked **Pre-release**. Download:

- **`openwrt-<version>-tplink_re900xd-luci-web-install.bin`**, where
  `<version>` is the OpenWrt version, for example
  `openwrt-25.12.6-tplink_re900xd-luci-web-install.bin`;
- `SHA256SUMS`.

Don't use the `...-sysupgrade.bin` file for a new install. It is only for
updating a unit that already runs OpenWrt.

In the commands below, replace the file name with the one you downloaded.

Check that the download is intact. The result must match the value in
`SHA256SUMS`.

- **Windows** (Command Prompt, in the download folder):
  `certutil -hashfile openwrt-25.12.6-tplink_re900xd-luci-web-install.bin SHA256`
- **macOS / Linux** (Terminal, in the download folder):
  `shasum -a 256 openwrt-25.12.6-tplink_re900xd-luci-web-install.bin`

If it does not match, download it again. Do not upload a file that fails this
check.

## 3. Optional: save your stock settings

In the TP-Link page, open **Settings > System Tools > Backup & Restore** and
click **Backup**. You only need this file if you go back to stock firmware
later.

> The backup file (`config.bin`) contains your Wi-Fi passwords, and they are
> easy to recover: the encryption key is the same on every unit. Keep the file
> private. See [docs/backup-format.md](docs/backup-format.md).

Write down your current Wi-Fi names and passwords. You will enter them again in
OpenWrt, and your devices will then reconnect by themselves.

## 4. Upload OpenWrt through the TP-Link page

1. In the TP-Link page, open **Settings > System Tools > Firmware Upgrade**.
2. Under the local upgrade section, click **Browse** and choose
   the `...-luci-web-install.bin` file you downloaded.
3. Click **Upgrade** and confirm.
4. **When the page shows that it is upgrading**, unplug the network cable
   between the extender and your router or switch, if there is one. **Leave the
   power connected.**

   On first start, OpenWrt behaves like a new router. It uses the address
   `192.168.1.1` and hands out addresses to anything connected to it. Unplugging
   it keeps it from interfering with your home network. The file is already on
   the extender at this point, so unplugging the network cable does not affect
   the upgrade.

   If you unplug too early and the upload fails, nothing has been changed.
   Reconnect it and start again.
5. Wait **5 minutes**. Do not remove power. The extender writes OpenWrt,
   restarts, and prepares its storage on the first start.

If the page refuses the file, nothing has been written, and the extender keeps
working normally. Check that you picked the right file and that the device is
an RE900XD V1.

## 5. Connect to OpenWrt

1. Connect your computer to any Ethernet port on the extender with a network
   cable.
2. **Turn off your computer's Wi-Fi** for now. Many home routers also use
   `192.168.1.1`, and the computer could end up talking to the router instead.
3. Your computer gets an address like `192.168.1.x` automatically. This can
   take up to a minute.
4. Open **`http://192.168.1.1`** in a browser. You see the OpenWrt login page
   (LuCI).
5. Log in with username **`root`** and an **empty password**.

Wi-Fi is off on a fresh OpenWrt install, so this first connection has to use a
cable.

## 6. Set a password

OpenWrt shows a warning that no password is set.

1. Go to **System > Administration**, tab **Router Password**.
2. Enter a strong password twice and click **Save**.

This password is also used for SSH (`ssh root@<address>`), which you need only
for advanced tasks.

## 7. Set up Wi-Fi

Go to **Network > Wireless**. You will see two radios: one for 2.4 GHz and one
for 5 GHz. Each has a disabled network called `OpenWrt`.

For each radio:

1. Click **Edit** on its network.
2. **Device Configuration**:
   - On the **Advanced Settings** tab, set **Country Code** to your country.
     This is required, and it decides which channels and power levels are
     allowed.
   - On the **General Setup** tab, choose the **Channel**. For 5 GHz, channels
     36 to 48 start immediately. Many higher channels require a 60-second radar
     check first in most countries.
3. **Interface Configuration**:
   - On the **General Setup** tab, set **ESSID** to your Wi-Fi name. Keep
     **Network** set to `lan`.
   - On the **Wireless Security** tab, set **Encryption**, then set **Key** to
     your Wi-Fi password. For **Encryption**, choose one of:
     - `WPA2-PSK/WPA3-SAE Mixed Mode`: adds WPA3 for devices that support it,
       while older devices keep using WPA2;
     - `WPA2-PSK`: the most compatible.

   If you use the same name and password as before, your devices reconnect
   without asking.
4. Click **Save**, then click **Enable** next to the network.

Click **Save & Apply** at the bottom of the page.

## 8. Turn it into an access point

By default OpenWrt acts as a router: it hands out addresses on its own
`192.168.1.x` network. As an access point, it should join your existing network
instead, and leave address handling to your router.

You need two things from your router: its address (for example `192.168.0.1`),
and a **free address** in the same range for the extender (for example
`192.168.0.2`). Pick one outside the range your router hands out, or reserve it
in the router.

Go to **Network > Interfaces** and click **Edit** on **lan**.

1. **General Settings** tab:
   - **IPv4 address**: the free address with `/24`, for example
     `192.168.0.2/24`. `/24` means netmask `255.255.255.0`, which most home
     routers use. If yours uses a different netmask, use that instead.
   - **IPv4 gateway**: your router's address, for example `192.168.0.1`.
2. **Advanced Settings** tab, **Use custom DNS servers**: your router's address.
3. **DHCP Server** tab:
   - **General Setup**: tick **Ignore interface**.
   - **IPv6 Settings**: set **RA-Service**, **DHCPv6-Service** and
     **NDP-Proxy** to **disabled**.
4. Click **Save**.

Now apply it. Use the small arrow next to **Save & Apply** and choose **Apply
unchecked**. Normal "Save & Apply" would undo the change after 90 seconds,
because your browser loses the connection when the address changes. That's
expected.

## 9. Plug it into your network

1. Plug the extender's Ethernet port into your router or switch.
2. Turn your computer's Wi-Fi back on. Unplug its cable, or leave it in: either
   way the computer joins your home network.
3. Open `http://<the address you chose>`, for example `http://192.168.0.2`, and
   log in.
4. Connect a phone to the new Wi-Fi and check that the internet works.

Your access point is now set up. The original TP-Link firmware is still on the
device in the second slot.

## 10. Optional: guest network on a VLAN

This needs a router or managed switch that supports VLANs, such as UniFi,
OpenWrt, pfSense or OPNsense. The switch port the extender is plugged into must
carry **VLAN 1 untagged** (home network) and **VLAN 2 tagged** (guest network).
Use your own VLAN numbers if they differ.

These commands enable VLAN filtering on the extender's bridge and create a
`guest` network without an IP address on VLAN 2. Run them over SSH
(`ssh root@<address>`), replacing the addresses with your own:

```sh
uci batch <<'EOF'
set network.vlan1=bridge-vlan
set network.vlan1.device='br-lan'
set network.vlan1.vlan='1'
add_list network.vlan1.ports='lan1:u*'
add_list network.vlan1.ports='lan2:u*'
add_list network.vlan1.ports='eth1:u*'
set network.vlan2=bridge-vlan
set network.vlan2.device='br-lan'
set network.vlan2.vlan='2'
add_list network.vlan2.ports='lan1:t'
add_list network.vlan2.ports='lan2:t'
add_list network.vlan2.ports='eth1:t'
set network.lan.device='br-lan.1'
set network.guest=interface
set network.guest.device='br-lan.2'
set network.guest.proto='none'
EOF
uci commit network
reload_config
```

To put a Wi-Fi network on the guest VLAN, go to **Network > Wireless**, click
**Edit** on it, and set **Network** to `guest`. You can also add a second
network on the same radio with **Add**. Your router handles guest addresses and
isolation on VLAN 2.

## Going back to TP-Link firmware

OpenWrt runs from one firmware slot, and the original TP-Link firmware is still
in the other. To start the TP-Link firmware again, log in over SSH and run:

```sh
if grep -q 'ubi.mtd=ubi1' /proc/cmdline; then fw_setenv tp_boot_idx; else fw_setenv tp_boot_idx 1; fi
reboot
```

The first line points the bootloader at the other slot. The device restarts
into the TP-Link firmware, with the settings it had before.

To return to OpenWrt later, upload the OpenWrt file again from the TP-Link page.

If `fw_setenv` reports a missing configuration file, create it first and then
repeat the commands:

```sh
grep u-boot-env /proc/mtd   # must show mtd1 ... "u-boot-env"
echo '/dev/mtd1 0x0 0x20000 0x20000' > /etc/fw_env.config
```

## Troubleshooting

| Problem | What to do |
|---|---|
| The TP-Link page refuses the file | Nothing was written. Check the model (RE900XD V1), the file name and its checksum. |
| `http://192.168.1.1` does not load | Wait a full 5 minutes after the upload, then reconnect the cable. Make sure the computer's Wi-Fi is off. If the computer has no `192.168.1.x` address, set it manually: IP `192.168.1.2`, mask `255.255.255.0`, no gateway. |
| Lost access after changing the LAN address | Connect by cable, set the computer manually to a free address in your home range, and open the new address. |
| 5 GHz Wi-Fi appears a minute late or changes channel | The channel needs a radar check (DFS). Choose a channel from 36 to 48 in the 5 GHz radio settings. |
| Software page can't install a kernel module (`kmod-*`) | Expected. This is a custom build, so kernel modules from the official OpenWrt repositories do not match its kernel. Ordinary packages install normally. |
| Want to start OpenWrt settings over | **System > Backup / Flash Firmware > Perform reset**. You will need the cable connection from step 5 again. |

## Updating OpenWrt later

New OpenWrt versions appear on the
[Releases](https://github.com/msaifuddin/re900xd-openwrt/releases) page.
Releases marked **Pre-release** are automatic builds that have not been run on
hardware yet.

1. In LuCI, open **System > Backup / Flash Firmware** and click
   **Generate archive** to save a backup of your settings.
2. Download the release's `...-sysupgrade.bin` file and check it against
   `SHA256SUMS`, as in [step 2](#2-download-and-verify-the-file).
3. On the same LuCI page, under **Flash new firmware image**, choose that file,
   keep **Keep settings** ticked, and click **Flash image**. Wi-Fi is down for
   about 3–5 minutes while it upgrades. Your settings stay.

To go back, flash the previous release's `...-sysupgrade.bin` the same way.

Do not flash other OpenWrt images (RE6000XD images, or files for other devices).
