# AOD on Windows IIS

## Quick start

Use IIS for HTTPS and run AOD separately on `127.0.0.1:8791`. Only sending
an AI request requires sign-in. **The IIS site folder must contain only the
generated `web.config`.** Keep the app, keys and database outside it.

- Use Windows Server with IIS 10, Windows PowerShell 5.1 or newer,
  [URL Rewrite 2.1](https://www.iis.net/downloads/microsoft/url-rewrite) and
  [Application Request Routing 3](https://www.iis.net/downloads/microsoft/application-request-routing).
- Download [AOD-windows-x64.zip](https://github.com/AnonymousAlloyLab/AOD/releases/download/v1.1.0/AOD-windows-x64.zip)
  and compare its `Get-FileHash` SHA-256 with the
  [release checksums](https://github.com/AnonymousAlloyLab/AOD/releases/tag/v1.1.0).
  Extract the entire archive to `C:\Apps` so that `C:\Apps\AOD\run.cmd`
  exists. The Windows x64 bundle includes Python and Java.
- Use a dedicated hostname with a valid certificate. Browsers must connect
  directly to IIS. Replace `https://aod.example.org` everywhere with your
  lowercase origin, including any nonstandard port. Omit the path, trailing
  slash and default port 443.

### 1. Start the backend without provider keys

Create `C:\AOD-private\public.json` on local NTFS. Restrict access to the
unprivileged backend account, SYSTEM and administrators. Give the backend
read access to the app and config, and permission to create its own
`state` folder. Leave that folder absent on first startup.

```json
{
  "deployment": "public",
  "public_origin": "https://aod.example.org",
  "verification": {
    "question": "Which word in red, seven, square names a color?",
    "answers": ["red"]
  },
  "account_db": "state/accounts.sqlite3",
  "providers": {}
}
```

Choose your own question and answers. Run this as the backend account and
leave the window open. The origin check prevents startup with a local or
mismatched profile.

```powershell
C:\Apps\AOD\run.cmd --port 8791 --config C:\AOD-private\public.json --require-public-origin https://aod.example.org
```

On a small host with a build that lists `--small-server` in `run.cmd --help`,
append that flag to the same command, including in Task Scheduler. It runs
one Alloy job at a time with a 256 MiB Java heap. At most four of eight
HTTP handlers can run or wait on solver work, leaving capacity for
browsing. Excess requests can receive HTTP 503. Use `--small-server` for
an always-on service. For short sessions, `--small-server=burst` reduces
JVM compilation work at startup and may cost more CPU later.
Allow extra RAM for Python, native JVM memory, Windows and IIS.
The v1.1.0 release predates the flag.

### 2. Set up the HTTPS proxy

**These two settings affect the entire IIS server.** Review existing sites
before changing them. On a dedicated server, run in administrator PowerShell.
Skip the last command if `HTTP_X_REAL_IP` is already allowed.

```powershell
$appcmd = "$env:SystemRoot\System32\inetsrv\appcmd.exe"
& $appcmd set config -section:system.webServer/proxy /enabled:true /preserveHostHeader:true /timeout:00:02:00 /commit:apphost
& $appcmd set config -section:system.webServer/rewrite/allowedServerVariables "/+[name='HTTP_X_REAL_IP']" /commit:apphost
```

Generate a **new** proxy directory. The script creates no sites or bindings.

```powershell
C:\Apps\AOD\deploy\iis\New-AodSiteRoot.ps1 -Destination C:\inetpub\AOD-proxy -PublicOrigin https://aod.example.org -BackendPort 8791
```

In IIS Manager, create a site rooted at `C:\inetpub\AOD-proxy`. Bind HTTPS
to the exact hostname and port with its certificate. Use **No Managed Code**,
enable **Anonymous Authentication** and disable **Windows Authentication**.
Grant IIS read access only to the proxy folder. Keep port 8791 private.

### 3. Check the public site

In a private window, open a submission, edit it, run a check and choose
**Explain example**. The summary should work with AI requests disabled.
Run these checks without cookies. Expect **401 with JSON** and **404**,
respectively.

```powershell
curl.exe -i https://aod.example.org/api/explain -H "Origin: https://aod.example.org" -H "Content-Type: application/json" -d "{}"
curl.exe -i https://aod.example.org/public.json
```

To offer AI, [configure a provider](https://github.com/AnonymousAlloyLab/AOD/blob/v1.1.0/docs/ai-setup.md)
in the private JSON and restart AOD. Verify **Create account** enables
sending and **Sign out** hides it again. Neither action calls a provider.

<details>
<summary>Unattended startup, upgrades and troubleshooting</summary>

- In Task Scheduler use **At startup** and the backend account. Set the
  program to `C:\Windows\System32\cmd.exe`, **Start in** to `C:\Apps\AOD`
  and arguments to `/d /c call run.cmd --port 8791 --config C:\AOD-private\public.json --require-public-origin https://aod.example.org`.
  Disable the time limit, restart on failure and prevent overlapping runs.
- If using the smaller [v1.0.0 portable ZIP](https://github.com/AnonymousAlloyLab/AOD/releases/tag/v1.0.0),
  put Python 3.13+ and 64-bit Java 17+ on the backend account's PATH.
- Preserve the private config and database across upgrades. Protect backups.
  AOD checks database and journal permissions and rejects links and junctions.
- The [ARR proxy](https://learn.microsoft.com/en-us/iis/extensions/url-rewrite-module/reverse-proxy-with-url-rewrite-v2-and-application-request-routing)
  preserves Host. The template replaces the [client IP header](https://learn.microsoft.com/en-us/iis/extensions/url-rewrite-module/setting-http-request-headers-and-iis-server-variables)
  with the direct peer address and passes through JSON errors. Limit traffic
  at IIS and keep bodies, cookies and credentials out of logs.
- For 502 check the backend and port. For 403 compare Host and Origin with
  the public profile. For 500.50 check the permitted variable. For 500.19
  check IIS modules and section delegation.

</details>
