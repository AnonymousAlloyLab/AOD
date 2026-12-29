# AOD · Output-directed debugging for Alloy

Edit an Alloy instance, answer follow-up questions and see which repairs
still fit your examples. AOD runs locally with 61,598 paired submissions
from [ACGN/CanDis v3.8.3](https://github.com/AlexandervonWu/ACGN/releases/tag/v3.8.3).
Browsing, editing and the Alloy solver work offline.

## Start

For **CanDis v3.8.3**, run `sh run.sh` or `run.cmd` from this checkout
with Python and JDK 17+ installed, or [build a package](docs/verification.md#build-a-self-contained-package).
The published AOD v1.1.0 downloads below still use the v3.8 targets.

**Python and Java are included.** Choose your download, extract it to a fresh
folder and start AOD from the extracted `AOD` directory. You only need a browser.

| Quick start | Download | Launch |
| --- | --- | --- |
| [Windows · x64](docs/standalone.md#windows) | [AOD-windows-x64.zip](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-windows-x64.zip) | Double-click `run.cmd` |
| [macOS · Apple silicon](docs/standalone.md#macos) | [AOD-macos-arm64.tar.gz](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-macos-arm64.tar.gz) | Double-click `run.command` |
| [macOS · Intel](docs/standalone.md#macos) | [AOD-macos-x64.tar.gz](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-macos-x64.tar.gz) | Double-click `run.command` |
| [Linux · x64 with glibc](docs/standalone.md#linux) | [AOD-linux-x64.tar.gz](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-linux-x64.tar.gz) | `sh run.sh` |

[Release notes and checksums](https://github.com/AnonymousAlloyLab/AOD/releases/tag/v1.1.0) · [Windows IIS deployment](docs/iis.md) · [Smaller v1.0.0 ZIP using installed Python and Java](docs/portable.md)

For a server with limited RAM, run `sh run.sh --small-server` or
`run.cmd --small-server` from this checkout or a package built from it.
The [small-server option](docs/verification.md#running-on-a-small-server)
shares one Alloy worker. The published v1.1.0 downloads predate this option.

Open [submission 6](http://127.0.0.1:8791/#6) and choose **Diagrams ↓**.
Select `Person$0` to compare its arrows in both trees. Click a change to
bring the matching atoms into view. Press Ctrl+C in the terminal to stop AOD.

![A selected teaching relation and the matching atom in both Alloy instances](docs/screenshots/compare.png)

## Explore

- [Edit instances and answer questions](docs/using-aod.md) · [Visual walkthrough](docs/visual-review.md)
- [Understand AI explanations](docs/explanations.md) · [Configure optional providers and accounts](docs/ai-setup.md)
- [Build from source and run the tests](docs/verification.md) · [Authentication proof](proof/README.md)

<a id="where-the-targets-come-from"></a>
<a id="how-exact-recovery-is-scored"></a>

The [recovery study](docs/recovery.md) compares repairs for 42,820 incorrect
submissions across Q0–Q8. The charts let you compare the original v3.8
scores with the same dialogues rescored under v3.8.3. The 18,778 correct
controls are excluded from edit scoring. See [target selection](docs/recovery.md#where-the-targets-come-from),
[scoring](docs/recovery.md#how-exact-recovery-is-scored) and
[expanded mutations](docs/studio.md).
