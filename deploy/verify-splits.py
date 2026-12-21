#!/usr/bin/env python3
"""Check a private set of preinstall splits on the build host before copying it."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent.preinstall import CLAUDE, CHATGPT

# Publisher certificate SHA-256, checked against each vendor's Android App Links.
SIGNERS = {
    CLAUDE.package: '305a1e8a432e5ec0c612b2465359c3b88e3c95d6253599ac6088562b818b64a0',
    CHATGPT.package: 'b24f4bfbb3cf293f938703b9d87027c1102cc36dc4fa206910e08927db40473c',
}


def verify(root, app):
    for relative, digest in app.files:
        path = root / relative
        with path.open('rb') as src:
            if hashlib.file_digest(src,'sha256').hexdigest() != digest:
                raise SystemExit(f'Unexpected SHA-256: {relative}')
        result = subprocess.check_output(['apksigner','verify','--min-sdk-version','33',
                                          '--max-sdk-version','33','--print-certs',path],text=True)
        signers = re.findall(r'^Signer #\d+ certificate SHA-256 digest: ([a-f0-9]+)$',result,re.M)
        if signers != [SIGNERS[app.package]]:
            raise SystemExit(f'Unexpected signing identity: {relative}')
        metadata = subprocess.check_output(['aapt','dump','badging',path],text=True,errors='replace')
        if not metadata.startswith(f"package: name='{app.package}' "):
            raise SystemExit(f'Unexpected package ID: {relative}')
        print('Verified',relative)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path,help='Directory containing claude/ and chatgpt/')
    args = parser.parse_args()
    for item in (CLAUDE,CHATGPT):
        verify(args.root,item)
