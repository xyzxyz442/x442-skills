"""A software security key, for the approval fixtures only (ADR 0031).

Signs a message as an `sk-ssh-ed25519@openssh.com` key would, with a flags byte the caller picks,
and prints an armored SSHSIG that `ssh-keygen -Y verify` checks exactly as it checks a hardware
signature. The user-presence bit (0x01) is then the one thing that differs between the two
fixtures, which is the point: the CLI's presence check is tested against real signature bytes
without a test bypass in the CLI. This is what OpenSSH's own regress suite does with sk-dummy.

Formats: PROTOCOL.sshsig (the blob and what is signed) and PROTOCOL.u2f (the security-key
signature); ssh-ed25519-sk.c (the signed data is sha256(application) || flags || counter ||
sha256(data)).

  uv run --no-project --with cryptography python3 sk_sign.py keygen KEYFILE
  uv run --no-project --with cryptography python3 sk_sign.py pubkey KEYFILE
  uv run --no-project --with cryptography python3 sk_sign.py sign KEYFILE NAMESPACE FLAGS < MSG
"""

import base64
import hashlib
import struct
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

KEY_TYPE = b"sk-ssh-ed25519@openssh.com"
APPLICATION = b"ssh:"


def string(b):
    return struct.pack(">I", len(b)) + b


def load(path):
    raw = open(path, "rb").read()
    return Ed25519PrivateKey.from_private_bytes(raw)


def public_blob(key):
    pk = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return string(KEY_TYPE) + string(pk) + string(APPLICATION)


def sign(key, namespace, flags, message):
    digest = hashlib.sha512(message).digest()
    tbs = (
        b"SSHSIG" + string(namespace) + string(b"") + string(b"sha512") + string(digest)
    )
    counter = 1
    signed = (
        hashlib.sha256(APPLICATION).digest()
        + bytes([flags])
        + struct.pack(">I", counter)
        + hashlib.sha256(tbs).digest()
    )
    sig = (
        string(KEY_TYPE)
        + string(key.sign(signed))
        + bytes([flags])
        + struct.pack(">I", counter)
    )
    blob = (
        b"SSHSIG"
        + struct.pack(">I", 1)
        + string(public_blob(key))
        + string(namespace)
        + string(b"")
        + string(b"sha512")
        + string(sig)
    )
    b64 = base64.b64encode(blob).decode()
    lines = [b64[i : i + 70] for i in range(0, len(b64), 70)]
    return (
        "-----BEGIN SSH SIGNATURE-----\n"
        + "\n".join(lines)
        + "\n-----END SSH SIGNATURE-----\n"
    )


def main(argv):
    cmd = argv[1]
    if cmd == "keygen":
        raw = Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        )
        open(argv[2], "wb").write(raw)
    elif cmd == "pubkey":
        print(
            "%s %s"
            % (KEY_TYPE.decode(), base64.b64encode(public_blob(load(argv[2]))).decode())
        )
    elif cmd == "sign":
        sys.stdout.write(
            sign(
                load(argv[2]),
                argv[3].encode(),
                int(argv[4], 0),
                sys.stdin.buffer.read(),
            )
        )
    else:
        sys.exit("usage: sk_sign.py keygen|pubkey|sign ...")


if __name__ == "__main__":
    main(sys.argv)
