# AOD quick starts

[Windows](#windows) · [macOS](#macos) · [Linux](#linux) · [Windows IIS](iis.md)

The AOD v1.2.0 portable ZIP includes CanDis v3.8.3 recovery targets.
Use this ZIP if you already have Python and Java installed. For bundled
runtimes, choose a [platform package](https://github.com/AnonymousAlloyLab/AOD/releases/tag/v1.2.0).

Download [AOD.zip](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.2.0/AOD.zip)
and [AOD.zip.sha256](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.2.0/AOD.zip.sha256)
to the same new folder. Keep the ZIP intact until you check it.
The ZIP includes the study data and compiled Alloy evaluator. You only
need Python, a 64-bit Java 17+ runtime and a browser.

## Windows

Install [Python 3.13+](https://www.python.org/downloads/windows/) and
[Java 17+](https://adoptium.net/temurin/releases/). Add both to PATH.
Open PowerShell in the download folder and check the versions and ZIP.

```powershell
python --version
java -version
$expected = ((Get-Content .\AOD.zip.sha256 -Raw) -split '\s+')[0]
if ((Get-FileHash .\AOD.zip -Algorithm SHA256).Hash -ne $expected) { throw "Checksum mismatch" }
```

If Python uses the Windows launcher, check `py -3 --version` instead.
After the checks pass, extract and start AOD.

```powershell
Expand-Archive .\AOD.zip -DestinationPath .
cd AOD
.\run.cmd
```

[Open the first example](#first-example). Next time, double-click `run.cmd`.

## macOS

Install [Python 3.10+](https://www.python.org/downloads/macos/) and
[Java 17+](https://adoptium.net/temurin/releases/). Choose **aarch64**
for Apple silicon and **x64** for Intel. In a native Terminal window,
type `cd `, drag the download folder into the window and press Return.

```sh
uname -m
python3 --version
java -version
shasum -a 256 -c AOD.zip.sha256
```

Expect `arm64` on Apple silicon or `x86_64` on Intel. After `AOD.zip: OK`,
run the following commands and [open the first example](#first-example).

```sh
unzip AOD.zip
cd AOD
sh run.sh
```

## Linux

Install Python 3.10+, a 64-bit Java 17+ runtime and `unzip` with your
distribution’s package manager. In the download folder, run

```sh
python3 --version
java -version
sha256sum -c AOD.zip.sha256
```

After `AOD.zip: OK`, start AOD and [open the first example](#first-example).

```sh
unzip AOD.zip
cd AOD
sh run.sh
```

## First example

Leave the terminal open. In [submission 6](http://127.0.0.1:8791/#6),
choose **Diagrams ↓** and select `Person$0`. Both trees should highlight
the same atom. The first Alloy evaluation can take a few seconds.

- **Stop** with Ctrl+C. Restart from the extracted `AOD` folder.
- **Port busy?** Append `--port 8792` to the launch command and open
  [port 8792](http://127.0.0.1:8792/#6).
- **Checksum mismatch?** Stop and download both files again from the
  [same release](https://github.com/AnonymousAlloyLab/AOD/releases/tag/v1.2.0).
- **Upgrading?** Extract to a fresh folder and pass `--config` with the
  path to your existing private config. Keep keys and account data separate.

Local use needs no account. Only **Send** contacts an external AI provider
and may incur charges. See [AI setup](ai-setup.md), [IIS deployment](iis.md)
or the [user guide](https://github.com/AnonymousAlloyLab/AOD/blob/v1.2.0/docs/using-aod.md).
