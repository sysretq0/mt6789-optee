#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify extracted keybox DER chain & keys and emit embedded_keybox.h."""

import argparse
import pathlib
import subprocess
import sys


def verify_keybox(extracted_dir: pathlib.Path) -> None:
    for alg in ("ec", "rsa"):
        chain_res = subprocess.run(
            [
                "openssl",
                "verify",
                "-CAfile",
                str(extracted_dir / f"{alg}_cert_2.pem"),
                "-untrusted",
                str(extracted_dir / f"{alg}_cert_1.pem"),
                str(extracted_dir / f"{alg}_cert_0.pem"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if chain_res.returncode != 0:
            raise RuntimeError(f"{alg} cert chain verification failed: {chain_res.stderr}")

        cert_pub = subprocess.check_output(
            ["openssl", "x509", "-in", str(extracted_dir / f"{alg}_cert_0.pem"), "-noout", "-pubkey"],
            text=True,
        )
        key_pub = subprocess.check_output(
            [
                "openssl",
                "pkey",
                "-inform",
                "DER",
                "-in",
                str(extracted_dir / f"{alg}_key.der"),
                "-pubout",
            ],
            text=True,
        )
        if not cert_pub or cert_pub != key_pub:
            raise RuntimeError(f"{alg} private key does not match {alg}_cert_0 public key")


def format_c_array(name: str, data: bytes) -> str:
    lines = [f"static const uint8_t {name}[] = {{"]
    for i in range(0, len(data), 12):
        chunk = ", ".join(f"0x{b:02x}" for b in data[i : i + 12])
        lines.append(f"\t{chunk},")
    lines.append("};")
    return "\n".join(lines)


def main() -> int:
    repo = pathlib.Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--extracted-dir",
        type=pathlib.Path,
        default=repo / "private" / "keybox" / "extracted",
    )
    ap.add_argument("--out", type=pathlib.Path, required=True)
    args = ap.parse_args()

    verify_keybox(args.extracted_dir)

    items = [
        ("embedded_ec_key_der", args.extracted_dir / "ec_key.der"),
        ("embedded_ec_cert_0_der", args.extracted_dir / "ec_cert_0.der"),
        ("embedded_ec_cert_1_der", args.extracted_dir / "ec_cert_1.der"),
        ("embedded_ec_cert_2_der", args.extracted_dir / "ec_cert_2.der"),
        ("embedded_rsa_key_der", args.extracted_dir / "rsa_key.der"),
        ("embedded_rsa_cert_0_der", args.extracted_dir / "rsa_cert_0.der"),
        ("embedded_rsa_cert_1_der", args.extracted_dir / "rsa_cert_1.der"),
        ("embedded_rsa_cert_2_der", args.extracted_dir / "rsa_cert_2.der"),
    ]

    parts = [
        "/* Auto-generated from the private keybox tree - DO NOT COMMIT */",
        "#ifndef EMBEDDED_KEYBOX_H_",
        "#define EMBEDDED_KEYBOX_H_",
        "",
        "#include <stdint.h>",
        "",
    ]
    for sym, path in items:
        data = path.read_bytes()
        parts.append(f"/* {path.name}: {len(data)} bytes */")
        parts.append(format_c_array(sym, data))
        parts.append("")
    parts.append("#endif /* EMBEDDED_KEYBOX_H_ */")
    parts.append("")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(parts))
    print(f"Generated {args.out} ({args.out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
