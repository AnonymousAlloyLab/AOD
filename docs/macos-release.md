# Rehearse a Mac release

Open [Mac disk images](https://github.com/AnonymousAlloyLab/AOD/actions/workflows/macos-release.yml)
and select **Run workflow → main → rehearse**. No Apple account is needed.
The default run builds on Apple silicon and Intel. It discards both test images,
uploads nothing and leaves [v1.1.0](https://github.com/AnonymousAlloyLab/AOD/releases/tag/v1.1.0) live.

Each job verifies the SHA-256 of the corresponding v1.1.0 archive before
extraction. It wraps that exact app and data in a Finder launcher. The staged
Alloy JAR omits optional native solver libraries. AOD uses Java SAT4J, and
the staged dependency manifest records both hashes.

The job signs the runtime files, app and disk image with ad hoc signatures.
It mounts the DMG read-only, starts the launcher without opening a browser,
checks all three repair menus using the included Python and Java, and verifies
shutdown. Offline tests simulate Apple responses. This run cannot establish
Developer ID trust or Gatekeeper acceptance.

For a local rehearsal on a matching Mac with Xcode and Python 3.13,
run these commands from the repository root. Use `x64` on Intel.

```sh
arch=arm64
curl -fL "https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-macos-$arch.tar.gz" -o "$TMPDIR/aod-$arch.tar.gz"
python3 -B -m unittest discover -s tests -p test_macos_release.py -v
python3 -B -m deploy.macos.build "$TMPDIR/aod-$arch.tar.gz" --arch "$arch"
```

## Prepare a future signed draft

1. Choose an authorized distributor. The **Developer ID Application** certificate
   identifies its owner publicly. Review Apple’s [signing](https://developer.apple.com/documentation/xcode/creating-distribution-signed-code-for-the-mac)
   and [notarization](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) requirements.
2. Create a GitHub environment named `macos-release`. Restrict deployment to
   `main` and require a trusted reviewer. Use environment secrets only. Keep
   private material outside the checkout, app configuration, logs and chat.
   Base64 is an encoding and provides no secrecy.

| Environment secret | Value |
| --- | --- |
| `MACOS_CERTIFICATE_P12_BASE64` | Base64 of a password-protected PKCS#12 export with the certificate and its private key |
| `MACOS_CERTIFICATE_PASSWORD` | Password for the export |
| `APPLE_TEAM_ID` | Certificate team ID |
| `ASC_KEY_P8_BASE64` | Base64 of an App Store Connect team API private key authorized for notarization |
| `ASC_KEY_ID` | API key ID |
| `ASC_ISSUER_ID` | Team API issuer UUID |

3. Review the exact commit, input hashes and version in the [workflow](../.github/workflows/macos-release.yml)
   and [app metadata](../deploy/macos/Info.plist). Select `notarize-and-draft`
   on `main` only when ready to submit both disk images to Apple.
4. Both rehearsals must pass first. The signing jobs use temporary keychains,
   hardened runtime and secure timestamps. Each submits the signed outer DMG,
   checks the accepted submission ID and image hash, staples and validates
   the ticket, checks Gatekeeper on the image and app, then repeats the smoke test.
   Only two successful jobs allow creation of a **draft** for v1.1.1 with
   SHA-256 and SHA-512 checksums. Nothing publishes automatically.
5. Before publishing manually, download both draft DMGs through a browser on
   clean matching Macs. Verify the checksums, install by dragging to Applications,
   launch from Finder and test Quit. Check offline launch with a fresh copy too.
   Leave Gatekeeper enabled. macOS can still ask for confirmation on first open.
