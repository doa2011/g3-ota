# G3 Dev cloud signing (key 2)

Recommended: sign on GitHub-hosted runners. No personal computer needs to remain on. The private key is never committed as a file and is never sent to the OTA server.

## One-time setup

The trusted export workflow is in the public source repository `doa2011/iotcloud-community-firmware`. Its signing job runs only from the default `main` workflow definition after a successful push build on the approved G3 development branch, or from its scheduled retry. It verifies the exact source workflow run, build artifact, G3 target keyring, paired MCU lock and binary hashes before signing.

Create a GitHub Actions Environment named `g3-dev-signing` in `doa2011/iotcloud-community-firmware`:

- Settings -> Environments -> New environment -> `g3-dev-signing`.
- Deployment branches: selected branches only, `main`.
- Do not add required reviewers if fully unattended signing is desired.
- Add an environment secret named `G3_RELEASE_PRIVATE_KEY`. Its value is the complete PEM contents, including the BEGIN/END lines.

The repository is public, but the environment secret is encrypted and is not visible in repository contents or to visitors. Access is limited to the signing job that references this environment. Protect the `main` branch and review changes to `.github/workflows/g3-dev-export.yml`; anyone able to change trusted workflow code on main could potentially misuse the secret. Secrets are not supplied to fork pull-request workflows.

The source repository's existing workflow token has only the permissions needed to read the completed build artifact and create the signed prerelease in that same repository. The OTA catalog polls the signed release and verifies the envelope before making it available to devices.

## Local fallback

If cloud signing is not enabled, the PEM may be kept outside the checkout and used locally:

```powershell
py -m pip install -r requirements-signing.txt
py scripts/sign_dev_local.py --key "C:\\Users\\Lee\\g3-release.pem" --check
py scripts/sign_dev_local.py --key "C:\\Users\\Lee\\g3-release.pem"
```

For CI-only testing, the signer accepts `--key-env G3_RELEASE_PRIVATE_KEY`; it loads the PEM directly from process memory and does not write a key file.

Never commit the PEM, add it as a normal repository file, paste it into chat, or put it in workflow logs. Do not generate a replacement Key ID 2 key: existing devices trust the enrolled public key.
