"""Generate a VAPID key pair for Web Push.

Run inside the API container:

    docker compose exec api python -m core.push_keys

Copy the two printed values into ``.env.production`` (or ``.env.development``)
as ``VAPID_PUBLIC_KEY`` and ``VAPID_PRIVATE_KEY``. Keep them stable: changing
the pair invalidates every browser subscription.
"""

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def generate_vapid_keys() -> tuple[str, str]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    private_raw = private_key.private_numbers().private_value.to_bytes(
        32,
        "big",
    )
    public_raw = private_key.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    return _b64url(private_raw), _b64url(public_raw)


def main() -> None:
    private_key, public_key = generate_vapid_keys()
    print(f"VAPID_PUBLIC_KEY={public_key}")
    print(f"VAPID_PRIVATE_KEY={private_key}")


if __name__ == "__main__":
    main()
