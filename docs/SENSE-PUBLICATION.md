# Sense resource publication

Public redistribution of the pinned HTC Home-derived pack is not established by the source README (archival, nostalgia, personal use); the source does not include a LICENSE at the pinned commit. Do not place the converted pack in public Pages without an applicable permission. The browser converter retrieves pinned files directly and creates a personal-use pack locally; it does not publish the output.

For an authorized full 120-entry pack, add its binary under `site/g3/dev/sense-<sha256>/sense.pack` and `site/g3/dev/sense-release.json` with schema 1, version, sha256, exact mcu_commit, and redistribution_evidence referencing actual permission/license. This metadata is a review requirement, not an automatic legal assessment. The Pages workflow validates the pack's decoded CRCs, directory, flash and cache limits and only inserts it into the compatible catalog. Existing WebUI d664928 supports Install Sense pack, SHA256 verification and the MCU's journaled replacement path. No fabricated descriptor or placeholder resource is published.

Browser output uses Canvas high-quality resize instead of Pillow Lanczos and can have different bytes/dimensions; hardware validation is still required. The device WebUI accepts the downloaded .pack through its local file control.
