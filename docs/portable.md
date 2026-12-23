# AOD for Windows, macOS and Linux

Extract the entire ZIP to a new directory. It includes the v3.8 study,
the web interface and the compiled Alloy evaluator. Install a 64-bit
Java 17 or newer runtime and Python 3.13 or newer on Windows. On macOS
and Linux, Python 3.10 or newer works. Both commands must be on PATH.
The ZIP needs no Java compiler, Node.js, pip packages or source checkout.

| System | Start from the extracted AOD directory |
| --- | --- |
| Windows | Double-click `run.cmd`, or run `.\run.cmd` in PowerShell |
| macOS or Linux | `sh run.sh` |

Open [AOD](http://127.0.0.1:8791/) in a browser. Leave the terminal open.
Press Ctrl+C there to stop. If the port is busy, append `--port 8792`
to the command and visit [the alternate port](http://127.0.0.1:8792/).

Local mode needs no account. All 61,598 submissions and the solver work
offline. The optional **Send** button for AI explanations uses an external
provider. See [AI configuration](ai-setup.md) and
[Windows IIS deployment](iis.md). Keep credentials and databases separate
from the archive and the website folder. For an upgrade, extract to a new
folder and point the launcher at your existing private `--config` file.

Get the [source, experiments and formal proof](https://github.com/AnonymousAlloyLab/AOD).
