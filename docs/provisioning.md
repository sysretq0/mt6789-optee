# Private Keybox Provisioning

The factory attestation keybox is device-specific secret material and is
**never** committed to this public repository. It is only needed when the
KeyMint TA should carry the device's factory EC/RSA attestation chains
(`CFG_EMBEDDED_KEYBOX=y`). Without it, the build produces an unprovisioned
KeyMint TA (`CFG_EMBEDDED_KEYBOX=n`).

## Expected layout

A private tree contains:

```
keybox/
  extracted/
    ec_key.der
    ec_cert_0.der  ec_cert_1.der  ec_cert_2.der
    rsa_key.der
    rsa_cert_0.der rsa_cert_1.der rsa_cert_2.der
    ec_cert_0.pem  ec_cert_1.pem  ec_cert_2.pem
    rsa_cert_0.pem rsa_cert_1.pem rsa_cert_2.pem
  attest_keybox.bin          # original blob, optional
prebuilt/
  tee_a.img                  # optional; stock tee.img zero-padded to 5 MiB
```

Keep it in a separate private repository (for example
`advan-x1-optee-private`) or a local git-ignored `private/` directory in this
checkout.

## Resolution order

`scripts/build.sh` uses the first candidate that contains `keybox/extracted`
or `prebuilt/tee_a.img`:

1. `$ADVAN_X1_OPTEED_PRIVATE`
2. `./private/`
3. `../advan-x1-optee-private/private/`
4. `../advan-x1-optee/private/`

`private/`, `stock/`, `upstream/` and `build/` are git-ignored.

## How the keybox is embedded

```bash
python3 scripts/gen_keybox_header.py \
    --extracted-dir "$ADVAN_X1_OPTEED_PRIVATE/keybox/extracted" \
    --out build/src/optee_keymint/keymaster/ta/include/embedded_keybox.h
```

The generator:

- verifies the EC and RSA chains with `openssl verify` (`cert_2` anchors,
  `cert_1` untrusted, `cert_0` leaf), and
- verifies that each `*_key.der` private key matches the `*_cert_0` public key.

It then emits `embedded_keybox.h` with `embedded_{ec,rsa}_key_der` and
`embedded_{ec,rsa}_cert_{0,1,2}_der` byte arrays. The KeyMint TA patch
(`patches/optee_keymint/0002`) seeds these into OP-TEE secure storage on TA
initialisation when the stored key is missing or its leaf certificate does
not match the embedded one.

## Build switches

| Variable | Effect |
|---|---|
| `ENABLE_KEYBOX=auto` (default) | Embed the keybox if a private tree is found |
| `ENABLE_KEYBOX=1` | Require the keybox; fail if missing |
| `ENABLE_KEYBOX=0` | Build an unprovisioned KeyMint TA |
| `ADVAN_X1_OPTEED_PRIVATE=<path>` | Private tree location |
| `STOCK_TEE_IMG=<path>` | Stock `tee.img` / partition dump for packing |

## Safety notes

- Do not commit `embedded_keybox.h` or the keybox DER/PEM files; the header
  is written under `build/` (git-ignored).
- The attestation keys are tied to the device's factory identity. Distributing
  them would let others forge attestation for that device.
- The public repository's CI runs with `ENABLE_KEYBOX=0` and no stock
  `tee.img`; it verifies the patch series and builds OP-TEE OS, the opteed
  cave and both TAs without requiring secret material.
