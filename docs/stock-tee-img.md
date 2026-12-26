# Stock `tee.img` Reference

`pack_tee_optee.py` patches a stock MediaTek `tee.img` container. The stock
image is not committed to this repository; extract it from the Advan X1
firmware preparation package:

```
https://storage.tugus.dev/misc/advanx1/preptool/ABPrepTool_AdvanX1_20250701.zip
```

```bash
mkdir -p stock
unzip -j ABPrepTool_AdvanX1_20250701.zip tee.img -d stock/
python3 scripts/teeimg.py list stock/tee.img
```

`tee.img` inside the zip is 770,048 bytes (752 KiB); the `tee_a` / `tee_b`
partition itself is 5 MiB (`0x500000`) and is zero-padded after the last
subpartition. `pack_tee_optee.py` accepts either the 752 KiB stock file (and
pads it) or a full 5 MiB partition dump.

## Container layout

MediaTek extended mkimg entries: 512-byte header (`magic 0x58881688`,
`ext magic 0x58891689`), followed by the payload and cert1/cert2
subpartitions, each 16-byte aligned. The `cert1`/`cert2` entries belong to
the preceding primary subpartition (`atf.*` then `tee.*`).

| idx | subpartition | offset | size (B) | SHA-256 |
|---:|---|---:|---:|---|
| 0 | `atf` (BL31 v2.4) | `0x000000` | 197,976 | `7551850dfa8b6f714259f7eebe7a9154324dab86968d9464f97025d8bed5e733` |
| 1 | `atf.cert1` | `0x030760` | 1,709 | `d95868b9d77a5244fda8f204beff625d316f8bbf066e278cb9ce56441fcd74c3` |
| 2 | `atf.cert2` | `0x031010` | 982 | `5b5748a9f481027e4164bf1fee8bf33492625ceaade85f645a760635ac567a6e` |
| 3 | `tee` (stock TEE) | `0x0315f0` | 562,176 | `331ad9f439f552307050b9290f2af7516d7357fee4b1c313ebbf22279ffe1df0` |
| 4 | `tee.cert1` | `0x0babf0` | 1,709 | `d6d77f969d5c1e0351106bf1ef686e48c22301e311fe51f5eb0d9dd9efadf01e` |
| 5 | `tee.cert2` | `0x0bb4a0` | 982 | `8597cb275350717a94d04a70256a0b1683ced7fb762a766af3b4ebeeec069fda` |

- Whole file: `sha256 22479697a5059d71a44bc8d580f5c30ec0ad30e12c118fa064e5262ea8e4baa2`
- Subpartitions end at `0x0bba80`; the remaining bytes to `0x500000` are zero.

The old private repository's `private/prebuilt/tee_a.img` was byte-identical
to this stock `tee.img` after zero-padding to 5 MiB. The public build no
longer needs that prebuilt dump.

## Extracting payloads

```bash
# List subpartitions with offsets and hashes
python3 scripts/teeimg.py list stock/tee.img

# Extract BL31 (atf) for inspection
python3 scripts/teeimg.py extract stock/tee.img atf build/stock-atf.bin

# Extract everything (atf.bin, atf.cert1.bin, ..., tee.cert2.bin)
python3 scripts/teeimg.py extract-all stock/tee.img build/stock-tee-parts/
```
