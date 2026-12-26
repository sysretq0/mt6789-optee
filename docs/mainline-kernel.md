# Mainline Linux Integration

The Advan X1 mainline kernel port (`advan-x1-mainline`) already reserves the
secure-world memory carveouts in `mt6789-advan-x1.dts`:

- `tee_mem` at `0x70000000`, 108 MiB no-map (OP-TEE uses the first 32 MiB)
- `tee_secmem` at `0x7f600000`, 8 MiB no-map (the 2 MiB static SHMEM lives
  here)

To expose OP-TEE to Linux, add the standard TEE firmware node to the board
DTS:

```dts
	firmware {
		optee {
			compatible = "linaro,optee-tz";
			method = "smc";
		};
	};
```

Enable the kernel drivers:

```
CONFIG_TEE=y
CONFIG_OPTEE=y
```

`CFG_CORE_DYN_SHM=y` in `patches/optee_os/0001` means the driver can also
register dynamic shared memory in addition to the static 2 MiB SHMEM.

## Userspace

- `tee-supplicant` (from `optee-client`) must run for TA loading and REE
  filesystem access; it exposes `/dev/tee0` and `/dev/teepriv0`.
- TAs built by this repo are loaded from `/lib/optee_armtz` (or the path given
  to `tee-supplicant --path`):
  - KeyMint: `dba51a17-0563-11e7-93b1-6fa7b0071a51.ta`
  - Gatekeeper: `4d573443-6a56-4272-ac6f-2425af9ef9bb.ta`
- The KeyMint / Gatekeeper TAs speak the Android Keymaster / Gatekeeper
  protocols and are intended for an Android HAL; on a mainline Linux userspace
  the generic OP-TEE test TAs or a custom CA can be used to validate the
  secure-world bring-up (`xtest` if built, or a small client using
  `libteec`).

## Flashing

Write `build/tee_a_optee.img` to both A/B slots so a failed slot cannot fall
back to an incompatible secure OS:

```bash
fastboot flash tee_a build/tee_a_optee.img   # or dd to /dev/block/by-name/tee_a
fastboot flash tee_b build/tee_a_optee.img
```

The `tee` payload contains only the OP-TEE OS core; the TAs in `build/ta/`
are installed separately in the root filesystem (`/lib/optee_armtz/`).
