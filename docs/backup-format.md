# Stock settings backup (`config.bin`) format

The stock firmware's **Settings > System Tools > Backup & Restore** produces a
`config.bin` file. This page describes its format and a security weakness in
it. It also shows how to read the settings, which helps when moving an existing
setup to OpenWrt.

## Format

The file has two nested encryption layers:

```text
config.bin = AES-256-CBC( zlib( HEADER16 + AES-256-CBC( zlib( XML ) ) ) )
```

Both layers use the same AES-256 key and IV. They are hard-coded in the stock
firmware at `/usr/lib/lua/luci/model/crypto.lua`, found by extracting the stock
root filesystem:

```text
key: 2EB38F7EC41D4B8E1422805BCD5F740BC3B95BE163E39D67579EB344427F7836
iv:  360028C9064242F81074F4C127D299F6
```

This key was already public for other TP-Link products, for example the
[RE200](https://www.lisenet.com/2023/gaining-ssh-access-to-tp-link-re200-wi-fi-range-extender/)
and the [Archer AX10](https://github.com/manalejandro/archer-ax10-root-exploit).
The RE900XD firmware `1.0.11 Build 20241230` still uses it.

The 16-byte `HEADER16` between the layers is not the MD5 of either layer, and
its meaning was not worked out. The decrypted XML is not well-formed (it has
tags like `<1 name="...">`), so it is read line by line.

## Security weakness

Every unit running this firmware shares the key. Anyone who has a backup file
can therefore read:

- the Wi-Fi passphrases, in plain text;
- the WPS PIN;
- the OneMesh backhaul credentials;
- the admin password field: 32 characters, apparently a hash.

Treat backup files as secrets. Don't post them in support forums, and don't
store them anywhere shared.

## Decoder

[`scripts/decode_tplink_backup.py`](../scripts/decode_tplink_backup.py) decrypts
a backup and prints its settings. It needs Python 3 and the `openssl` command.
Secrets are masked unless you ask for them:

```sh
python3 scripts/decode_tplink_backup.py config.bin                 # passwords masked
python3 scripts/decode_tplink_backup.py config.bin --show-secrets  # passwords shown
python3 scripts/decode_tplink_backup.py config.bin --xml out.xml   # write the XML (mode 600)
```

## Useful settings for moving to OpenWrt

| XML path | Meaning |
|---|---|
| `sysmode/global[sysmode]/mode` | `ap` = access-point mode |
| `smartip/smartip[settings]/lanip`, `mask`, `gw` | Management address |
| `dhcp_server/dhcp_server[settings]/dhcpServer` | `0` = DHCP server off |
| `wifi{2G,5G}_Cfg/apCfg[settings2]/localApSsid` | Wi-Fi name per band |
| `wifi{2G,5G}_Cfg/apCfg[settings2]/password` | Wi-Fi passphrase (plain text) |
| `.../apCfg/psk_wpaVersion`, `psk_wpaEncryption` | `2`, `2` = WPA2 with AES |
| `.../apCfg/apBssEnabledApMode` | Network enabled in AP mode |
| `wifi{2G,5G}_Cfg/radioCfg[settings5]/channel` | `0` = automatic |
| `wifi{2G,5G}_Cfg/guestApCfg[settings7]/...` | Guest network and its isolation |
| `wificommonCfg/.../WIFIRegion` | Wi-Fi country |
| `system/system/timezone` | Time zone |
