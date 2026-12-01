# G3 paired-build and independent-release policy

The OTA catalog remains hosted only on GitHub Pages:

- https://doa2011.github.io/g3-ota/g3/dev/manifest.json

## Release rules

- Changes outside the cross-component contract paths are independent. The newest successful ESP32 and MCU artifacts may be published together without rebuilding the peer.
- Changes to the ESP32 screen protocol/OTA/media bridge, the MCU protocol directory, or the listed MCU public OTA/media interfaces require a joint pair.
- A joint pair is publishable only when the ESP32 artifact's \`screen-source.lock.json\` commit exactly matches the MCU artifact commit.
- If the required peer artifact is missing, the coordinator dispatches the peer's existing workflow. It never edits source locks or silently builds a different commit.
- Missing impact metadata on a new candidate is treated as joint. An already-published component may be retained as a trusted baseline while the other component receives a proven independent update; a new candidate with unknown impact still fails closed.
- The manifest is updated only after both required artifacts, signatures, and hashes validate. Previous catalog contents remain live if a joint pair is incomplete.

The path policy is explicit in \`scripts/pair_policy.py\`. When adding a new cross-component wire/API contract, add its path to the policy and add a regression test. Ordinary HTC Sense rendering, weather animation, fonts, and other MCU-local changes should not be added to the peer-trigger list.

## One-time cross-repository dispatch credential

GitHub's automatically provided \`GITHUB_TOKEN\` is scoped to the repository that owns the workflow. The OTA coordinator therefore uses an optional fine-grained token stored only in the \`doa2011/g3-ota\` repository:

- Secret name: \`G3_CI_DISPATCH_TOKEN\`
- Repository access: \`doa2011/iotcloud-community-firmware\` and \`doa2011/iotcloud-bry88bba15g-screenmcu\`
- Minimum repository permissions: Actions **Read and write**; Contents **Read-only**
- No Cloudflare, distribution, or cache credentials are used.

Without this secret, the coordinator still evaluates the dependency graph and reports the exact peer build required, but it does not claim to have dispatched it. Manual dry-run is available through the workflow's \`dry_run\` input.

The coordinator runs every 10 minutes. The Pages publisher retains its existing 30-minute fallback sync. Source exporters accept both successful push builds and successful coordinator-triggered \`workflow_dispatch\` builds.
