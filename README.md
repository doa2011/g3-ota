# G3 OTA Release Repository

This repository hosts immutable firmware and resource artifacts for the BRY88BBA15G custom update catalog.

## 一键编译、签名与发布 Dev / One-click Dev publication

打开 [Publish G3 firmware (one click)](https://github.com/doa2011/g3-ota/actions/workflows/publish-g3.yml)，点击 Run workflow，选择 main。默认 operation=publish、ESP32 branch=main、MCU branch 留空，自动匹配 ESP32 的精确 MCU source lock。也可选择 preflight 仅检查来源和兼容关系，不编译、不签名、不发布。

仅允许已经合入各自 main 的源码提交。历史 MCU lock 必须有一个仍指向准确提交的可编译分支；不会擅自改锁或改用最新 MCU。自动调度两端编译并等待成功，然后使用两端仓库的 Manual verified G3 export，ESP32 继续使用原有 g3-dev-signing 环境中的 Key 2，验证实际 CI 二进制、签名和配套关系后，仅更新 Dev manifest，部署 Pages，核对线上两个文件的 SHA256。任一步失败则停止，不将旧版或未签名文件冒充本次发布。已有不可变同提交 Release 必须与新编译字节一致，否则停止，需新源码提交。stable/beta 不改动。

一次性凭证：本仓库 Actions secret G3_CI_DISPATCH_TOKEN 必须可读取两个源码仓库、读取其 Actions 产物并拥有 Actions write 权限，以调度编译和手动导出。ESP32 仓库 g3-dev-signing 环境沿用已有 G3_RELEASE_PRIVATE_KEY。不要将私钥移到 OTA 仓库，不要提交密钥或令牌。现有定时收集流程保留；手动导出的新候选在本次发布前不参与定时收集，后续仍可发布符合既有自动规则的候选版本。需要仅重新部署现有目录时，继续运行 Deploy G3 OTA Pages。

## Public catalog URL

Once GitHub Pages is enabled with **Settings → Pages → Build and deployment → Source: GitHub Actions**, the development catalog will be served at:

`https://doa2011.github.io/g3-ota/g3/dev/manifest.json`

Stable and beta channels use the same layout:

- `g3/stable/manifest.json`
- `g3/beta/manifest.json`
- `g3/dev/manifest.json`

A catalog is intentionally absent until the first real, tested release is published. Do not create a fake manifest or placeholder firmware.

## Layout

Each manifest references immutable, build-numbered assets, for example:

```
site/
  index.html
  .nojekyll
  g3/
    dev/
      manifest.json
      build-1029/
        firmware.ota.bin.signed
        screen_firmware.bin
        sense.pack
```

Publish the asset directory first and update `manifest.json` last. Never replace files inside an existing build directory.

## Manifest contract

- `schema` is 1.
- `model` is `BRY88BBA15G`.
- `channel` is `stable`, `beta`, or `dev`.
- `build` is a monotonically increasing integer.
- `components` contains one or more of `esp32`, `mcu`, `sense`, `font`.
- Every component declares `version`, `size`, `sha256`, and a safe relative `url`.
- ESP32 online installation accepts only a `PHOTA001` signed package with `format: "signed"`. Raw ESP images are download-only and must never be sent to the signed OTA endpoint.
- MCU images are checked against the current device installer size and MCU installation protocol.
- SHA-256 detects transfer or storage corruption. It does **not** authenticate a publisher. ESP32 signature verification against a key already trusted by the device remains mandatory.

See [manifest schema](schema/manifest.schema.json) and [release procedure](docs/RELEASE.md).

## Security

Never commit private signing keys, access tokens, device passwords, or signing secrets. Public verification keys may be committed after they have been reviewed and enrolled in a firmware release. Keep the existing upstream OTA key trusted during migration.

## Current status

GitHub Pages is deployed. Dev publication is automatic from approved, successful **push** and coordinator-dispatched **workflow_dispatch** builds. Independent renderer/UI changes can publish without rebuilding the peer; changes to the cross-component screen protocol, OTA, or media contract require an exact ESP32 screen-source lock and a matching MCU build. The source repositories export immutable prereleases with their own scoped GITHUB_TOKEN. The pair coordinator checks every 10 minutes and dispatches only a missing required peer build; Pages collects and verifies the newest safe pair every 30 minutes (or on workflow dispatch), persists immutable assets, and publishes the manifest last. Cross-repository dispatch uses the optional G3_CI_DISPATCH_TOKEN secret in this repository. Dev candidates are CI-tested, not necessarily hardware-tested. Raw ESP32 remains download-only in Dev. Signed online ESP32 installation and beta/stable promotion require separate key enrollment and hardware acceptance. HTC-derived Sense packs are not publicly redistributed; use the local converter.

### G3 ESP32 signed Dev publication

The current Sense HD ESP32 already trusts model-scoped key 2; the original key 1 remains unchanged. Keep the matching private PEM outside this repo and on the owner's signing machine. See `docs/LOCAL-SIGNING.md` for setup. The local signer validates exact successful push CI, target keyring, raw image, paired MCU lock and hashes, and emits a separate immutable signed prerelease. The collector verifies the P-256 signature and exact payload, promotes the same build to signed, and retains the last signed pair until a newer signed pair exists. No signing key in GitHub or workflow logs.

## Sense resources

Mobile personal-use conversion: https://doa2011.github.io/g3-ota/sense-builder/ . The browser fetches original pinned PNGs directly from their source, verifies Git blob hashes and builds the pack in local memory. No source PNGs or converted proprietary package are hosted here. Canvas resizing can differ from the Python reference. Public catalog publication requires explicit redistribution evidence; see `docs/SENSE-PUBLICATION.md`.


See [G3 paired-build and independent-release policy](docs/PAIR-BUILD.md) for the path-based dependency rules, coordinator behavior, and one-time dispatch credential.
