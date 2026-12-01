# Local G3 Dev signing (key 2)

The matching P-256 private key must remain on the owner's machine, outside the checkout. Do not paste it into chat, commit it, or transfer it into Actions. Existing G3 Sense HD firmware already includes model 6/key 2. Keep key 1.

## Windows setup

Install Python 3.10+ and GitHub CLI (`gh`), authenticate locally with `gh auth login` using the owner account. Clone this repository and review the signing code before running. Install the pinned dependency:

```powershell
py -m pip install -r requirements-signing.txt
py scripts/sign_dev_local.py --key "D:\\keys\\g3-release.pem" --check
py scripts/sign_dev_local.py --key "D:\\keys\\g3-release.pem"
```

Replace the example path with the existing key path. --check performs full signing and verification without publishing. The second command creates an immutable signed prerelease. No key is printed or copied. Only the signed binary is uploaded.

For automatic signing, run the included PowerShell installer from the reviewed checkout:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/register-local-signer.ps1 -KeyPath "D:\keys\g3-release.pem"
```

It runs the local signing preflight and registers a task every 15 minutes under the current logged-in user, with the reviewed checkout as its working directory. Do not automatically pull/execute new source on the signer host. Keep the signing host and its account protected. Stop the task to suspend signing. Change --branch only after reviewing a new approved branch. Use an isolated account/host for unattended use.

The server polls every 30 minutes and verifies the signature before publishing. The catalog retains the actual firmware identity, while the signature envelope uses a canonical rc version. An already published raw build is promoted to signed without replacing old bytes. The WebUI offers online install only for signed ESP32 assets. Stable/beta require separate acceptance.

If the key is unavailable or fails to match, no signed release is produced. Do not generate a replacement key with ID 2: it would not be trusted by existing devices. For loss of the original key, use a separately reviewed key rotation and manual enrollment procedure. No device-side verification bypass.
