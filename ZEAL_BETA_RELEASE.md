# Anarky Zeal beta publishing (QuarmPlus v1.2)

## Transfer and generate

Place your compiled standard and private ZIPs in a local-only release staging directory on the Linux development box, outside the Git checkout. Use a versioned folder such as `~/projects/releases/Zeal/beta27`. Do not transfer the private ZIP to GitHub. Use the exact archive filenames produced by your Windows build.

The generator needs Python 3.8+ and only the standard library. It hashes the actual `zeal.asi` bytes inside each ZIP without extracting or executing them. It does not record user paths. Standard and private builds must differ; an identical binary is rejected. Example:

```bash
cd ~/projects/releases/Zeal/beta27
python3 ~/projects/QuarmPlus/quarmplus_beta.py \
  --tag v1.5.2-beta27 \
  --standard Zeal_1.5.2_Beta27.zip \
  --private Zeal_1.5.2_Beta27_Private.zip \
  --output zeal-builds.json
```

Use the corresponding versioned tag when generating every future manifest. The `private` variant contains only its binary hash and a private distribution flag. It contains no download URL, filename, archive hash or private code. The standard entry contains both ZIP and binary SHA-256 hashes and the standard ZIP filename.

## Publish

Install and authenticate GitHub CLI on the Linux box (for Debian, `sudo apt install gh`, then `gh auth login`). Commit and push the exact **standard** Zeal source that was compiled. Keep the private code/patch and archive outside the public source branch if they are internal. Verify the source commit before publishing.

From that clean Zeal checkout:

```bash
cd ~/projects/Zeal
git status
git remote -v
git log -1 --oneline

# Push the current standard source branch only when it is ready.
git push -u origin HEAD
```

Once the standard source is pushed, publish the release:

```bash
stage="$HOME/projects/releases/Zeal/beta27"
gh release create v1.5.2-beta27 \
  "$stage/Zeal_1.5.2_Beta27.zip" "$stage/zeal-builds.json" \
  --repo AnarKyx01/Zeal --target "$(git rev-parse HEAD)" \
  --prerelease --title "Anarky Zeal Beta 27" \
  --notes "Standard beta; private fingerprint for detection only."
```

The private ZIP must never be an upload argument. Do not commit the release archives or private files. GitHub generates source archives automatically for the tag.

## Automate future releases

The helper `tools/publish_zeal_beta.sh` regenerates the manifest then publishes exactly two assets (standard ZIP and JSON). It refuses a dirty tracked source tree and a tag that already exists remotely. It does not push your source; do that first. From a clean Zeal checkout:

```bash
bash ~/projects/QuarmPlus/tools/publish_zeal_beta.sh \
  v1.5.2-beta28 \
  "$HOME/projects/releases/Zeal/beta28/Zeal_1.5.2_Beta28.zip" \
  "$HOME/projects/releases/Zeal/beta28/Zeal_1.5.2_Beta28_Private.zip"
```

Alternatively, copy `quarmplus_beta.py` and `tools/publish_zeal_beta.sh` into the same folder in the Zeal repository (e.g. `tools/`) and call that copy after your ordinary build and ZIP-packaging steps. This supports running the generator on Windows too:

```powershell
py -3.14 .\tools\quarmplus_beta.py --tag v1.5.2-beta28 --standard .\output\Zeal_1.5.2_Beta28.zip --private .\output\Zeal_1.5.2_Beta28_Private.zip --output .\output\zeal-builds.json
```

Use your actual packaging output paths. Run the generator after both archives have been finalized; rebuilding either binary may change the hashes. Do not overwrite an existing release with a different binary under the same tag.

## Detection before publishing / offline

For detection before GitHub upload, copy the generated `zeal-builds.json` beside `QuarmPlus.exe` or `QuarmPlus.py` (not into the game folder). Click **Check for Updates**. It can identify the local fingerprint even if the fork does not have a published release yet. After publishing, all valid released manifests are discovered and cached in `zeal-beta-cache.json`.

QuarmPlus will not download private ZIPs, nor auto-switch a verified private build to standard. The Private ZIP must be installed via your internal process. If you deliberately choose the standard or official version in the menu and click install, you are choosing to replace the installed build. A new local build without any published/local fingerprint remains unknown.

Standard releases are hash-checked before installation. Matching identical binaries across multiple tags cannot reliably establish a unique version; the launcher declines to guess unless a previously verified exact record already exists.

A mock Linux release-helper test verified that only the standard archive and manifest are passed to the GitHub CLI. No actual Git push, GitHub publication, or native Windows build was performed for v1.2 during development.
