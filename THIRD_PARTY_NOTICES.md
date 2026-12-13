# Third-party components

## python-qrcode 8.2

The `_ui_lib/qrcode` directory contains python-qrcode 8.2, maintained by Lincoln Loop and contributors.

- Project: https://github.com/lincolnloop/python-qrcode
- Package: https://pypi.org/project/qrcode/8.2/
- License: BSD; full original notice is retained in `_ui_lib/qrcode-8.2.dist-info/LICENSE`.

The QR library is bundled to avoid a separate pip installation for the desktop app.

## cloudflared

cloudflared is not bundled in this source release. When needed, the application downloads the official release from https://github.com/cloudflare/cloudflared and checks the SHA-256 digest supplied by the release API before execution.

cloudflared is maintained by Cloudflare and is licensed separately under Apache-2.0. Use of Cloudflare services is subject to Cloudflare's terms. Local downloaded binaries are excluded from this repository.
