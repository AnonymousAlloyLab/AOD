# AOD · Output-directed debugging for Alloy

Edit an Alloy instance, answer follow-up questions and see which repairs
still fit your examples. AOD runs locally with 61,598 paired submissions
from ACGN v3.8. Browsing, editing and the Alloy solver work offline.

**[Download AOD.zip](https://github.com/AnonymousAlloyLab/AOD/releases/latest/download/AOD.zip)**
· [SHA-256](https://github.com/AnonymousAlloyLab/AOD/releases/latest/download/AOD.zip.sha256)
· [Release notes and checksums](https://github.com/AnonymousAlloyLab/AOD/releases/latest)

## Start

Install 64-bit Java 17+ and Python. Follow your platform guide to verify
and extract the ZIP, then start AOD from the extracted folder.

| Quick start | Python | Launch |
| --- | --- | --- |
| [Windows](docs/portable.md#windows) | 3.13+ | Double-click `run.cmd` |
| [macOS · Apple silicon and Intel](docs/portable.md#macos) | 3.10+ | `sh run.sh` |
| [Linux](docs/portable.md#linux) | 3.10+ | `sh run.sh` |
| [Windows Server · IIS](docs/iis.md) | 3.13+ | Run AOD behind the IIS HTTPS proxy |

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
submissions across Q0–Q8. The 18,778 correct controls are excluded from
edit scoring. See [target selection](docs/recovery.md#where-the-targets-come-from),
[scoring](docs/recovery.md#how-exact-recovery-is-scored) and
[expanded mutations](docs/studio.md).
