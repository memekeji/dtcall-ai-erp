import argparse
import base64
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def main():
    parser = argparse.ArgumentParser(description='Create an Ed25519 DTCall release-signing key outside the repository.')
    parser.add_argument('--private-key-file', type=Path, required=True)
    args = parser.parse_args()
    key = Ed25519PrivateKey.generate()
    raw = base64.b64encode(key.private_bytes(serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw, serialization.NoEncryption())) + b'\n'
    descriptor = os.open(args.private_key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'wb') as output:
        output.write(raw)
    public = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode('ascii')
    print('Private signing key created. Store it in a restricted release environment; never commit or package it.')
    print('Release public key (pin in a separate trusted bootstrap channel):')
    print(public)


if __name__ == '__main__':
    main()
