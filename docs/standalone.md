# AOD standalone quick starts

[Windows](#windows) · [macOS](#macos) · [Linux](#linux) · [Windows IIS](iis.md)

**Python, Java, the Alloy solver and the study data are included.**
If you already extracted the package, run `run.cmd` on Windows or
`sh run.sh` on macOS and Linux from the `AOD` folder. Then
[open the first example](#first-example).

Check the **Submissions** badge for the bundled ACGN version. Builds from
the current checkout use CanDis v3.8.3. The published v1.1.0 downloads below
use v3.8. Use the checksum supplied alongside your own archive.

For a new download, save the archive and its SHA-256 file together in a
new folder. Run the commands for your platform in that folder. If the
checksum fails, stop and download both files again from the
[same release](https://github.com/AnonymousAlloyLab/AOD/releases/tag/v1.1.0).

## Windows

Download [AOD-windows-x64.zip](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-windows-x64.zip)
and [its SHA-256 file](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-windows-x64.zip.sha256).
Open PowerShell in that folder.

```powershell
$zip = "AOD-windows-x64.zip"
$expected = ((Get-Content "$zip.sha256" -Raw) -split '\s+')[0]
if ((Get-FileHash $zip -Algorithm SHA256).Hash -eq $expected) {
    Expand-Archive $zip -DestinationPath . -ErrorAction Stop
    .\AOD\run.cmd
} else {
    throw "Checksum mismatch"
}
```

Next time, double-click `run.cmd` in the extracted `AOD` folder.
For paths with non-English characters, the Windows launcher can use a
temporary directory link for Java. If your system blocks it, extract to
a short path such as `C:\Apps\AOD`.

## macOS

The bundled runtimes require macOS 11 or later. Choose
**Apple menu → About This Mac** to find your processor.

| What you see | Download | Checksum |
| --- | --- | --- |
| **Chip** with an Apple name | [AOD-macos-arm64.tar.gz](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-macos-arm64.tar.gz) | [SHA-256](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-macos-arm64.tar.gz.sha256) |
| **Processor** with an Intel name | [AOD-macos-x64.tar.gz](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-macos-x64.tar.gz) | [SHA-256](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-macos-x64.tar.gz.sha256) |

In Terminal, type `cd `, drag the download folder into the window and
press Return. For Intel, change `arm64` to `x64` in the first line.

```sh
archive=AOD-macos-arm64.tar.gz
shasum -a 256 -c "$archive.sha256" && tar -xzf "$archive" && sh AOD/run.sh
```

Next time, double-click `run.command` in the `AOD` folder.
The AOD launcher is unsigned and the package has no Apple notarization.
If macOS blocks it, follow your organization's software approval process.

## Linux

The bundled runtimes require x86-64 Linux with glibc 2.17 or later. Download
[AOD-linux-x64.tar.gz](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-linux-x64.tar.gz)
and [its SHA-256 file](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-linux-x64.tar.gz.sha256).
In a terminal, run

```sh
archive=AOD-linux-x64.tar.gz
sha256sum -c "$archive.sha256" && tar -xzf "$archive" && sh AOD/run.sh
```

## First example

Leave the terminal open. In your browser, open
[submission 6](http://127.0.0.1:8791/#6), choose **Diagrams ↓** and
select `Person$0`. Both trees should highlight the same atom.

- **Stop** with Ctrl+C in the terminal.
- **Port busy?** Add `--port 8792` to the launch command and open
  [port 8792](http://127.0.0.1:8792/#6).
- **Upgrading?** Keep the entire new folder together. Use `--config` with
  the path to your private config to reuse your settings.

Local use needs no account. Only **Send** contacts an external AI provider
and may incur charges. See [AI setup](ai-setup.md), [IIS deployment](iis.md)
or the [user guide](https://github.com/AnonymousAlloyLab/AOD/blob/v1.1.0/docs/using-aod.md).
