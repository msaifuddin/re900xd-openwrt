# Upstream reference files

These are unmodified copies of OpenWrt source files, kept for comparison with
[`openwrt-overlay/`](../openwrt-overlay/). They are licensed under OpenWrt's
licenses (mainly GPL-2.0).

| File | Source |
|---|---|
| `mt7986b-tplink-re6000xd.dts` | [`target/linux/mediatek/dts/mt7986b-tplink-re6000xd.dts` at 9e49593](https://github.com/openwrt/openwrt/blob/9e49593ff7f9860fc7901c17977ce2ec976adb4c/target/linux/mediatek/dts/mt7986b-tplink-re6000xd.dts) (the original RE6000XD port) |
| `latest-mt7986b-tplink-re6000xd.dts` | Same file at [4fa2eaec](https://github.com/openwrt/openwrt/tree/4fa2eaec7fd5f105f0c3ea0f16cdc1a955407e92/target/linux/mediatek) |
| `latest-filogic.mk` | `target/linux/mediatek/image/filogic.mk` at 4fa2eaec |
| `latest-02_network` | `target/linux/mediatek/filogic/base-files/etc/board.d/02_network` at 4fa2eaec |
| `latest-11-mt76-caldata` | `target/linux/mediatek/filogic/base-files/etc/hotplug.d/firmware/11-mt76-caldata` at 4fa2eaec |

`shasum -a 256 -c SHA256SUMS` in the repository root verifies them.
