# Release procedure

## 1. Enable GitHub Pages

In repository Settings → Pages, set **Build and deployment → Source** to **GitHub Actions**. The Pages workflow validates the complete site before deployment.

The site root is the `site/` directory. Its expected base URL is
`https://doa2011.github.io/g3-ota/`.

## 2. Publish a channel

Use monotonically increasing build numbers independently per channel. Store artifacts in an immutable build directory:

`site/g3/<channel>/build-<number>/`

Create and validate all assets first. Then add or replace `site/g3/<channel>/manifest.json` in the same commit. Never overwrite an asset belonging to a previously published build.

## 3. Required manifest

Example shape (hashes and sizes below are illustrative; never copy them into a release):

```json
{
  "schema": 1,
  "model": "BRY88BBA15G",
  "channel": "dev",
  "build": 1,
  "components": {
    "esp32": {
      "version": "1.0.0-<commit>",
      "size": 1234567,
      "sha256": "<64 lowercase hex>",
      "url": "build-1/firmware.ota.bin.signed",
      "format": "signed"
    },
    "mcu": {
      "version": "0.0.0-<commit>",
      "size": 421888,
      "sha256": "<64 lowercase hex>",
      "url": "build-1/screen_firmware.bin"
    }
  },
  "changelog": ["Describe tested changes here"]
}
```

## 4. Trust model

SHA-256 is a corruption check, not publisher authentication. ESP32 packages must use the PHOTA001 P-256 signature envelope and a key ID already trusted by the installed firmware. Keep the upstream key active during migration. Never turn off signature verification or upload raw ESP32 images to the signed OTA endpoint.

The MCU path must continue through the existing screen image upload, stage/install state machine, image MD5/size checks and recovery gates. Do not bypass fault recovery or startup checks.

## 5. Current limitations

This repository currently provides a validated static hosting site and catalog contract. It does not yet hold a signing private key, firmware artifacts, an automatically generated release manifest, or a cross-repository CI publishing credential. Those are added only after the custom public key has been reviewed and enrolled in a device firmware build.
