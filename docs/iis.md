# AOD on Windows IIS

IIS terminates HTTPS and forwards the site to an AOD process on
`127.0.0.1`. Host the app at the root of a dedicated HTTPS origin.
The IIS folder contains **only** a generated `web.config`. Never set
the physical path to the checkout, extracted app or private state directory.
The PowerShell generator only creates a new directory. It does not change
IIS, bindings, firewall rules, certificates or other sites.

## 1. Prepare AOD

Use Windows Server with IIS 10, CPython 3.13+ and 64-bit Java 17+ on PATH.
Extract the ZIP under `C:\Apps\AOD`. For a source checkout use a JDK.
Use an unprivileged Windows identity for the backend. Give it read access
to the app and to a private configuration, and write access to its own
state location. The IIS pool needs read access only to the proxy folder.

Create a private `C:\AOD-private\public.json` outside the site. This
example leaves remote providers off while you verify the deployment.
Replace the origin and the example registration question and answers.

```json
{
  "deployment": "public",
  "public_origin": "https://aod.example.org",
  "verification": {
    "question": "Which word in red, seven, square names a color?",
    "answers": ["red"]
  },
  "account_db": "state/accounts.sqlite3",
  "daily_ai_limit": 20,
  "providers": {}
}
```

Use a trusted local NTFS parent. Leave the new `state` folder absent.
AOD creates it with private permissions, then checks owner and inherited
access for the database and SQLite journals. Existing shared permissions,
linked files and Windows junctions are rejected. Keep the private JSON
and any [provider key files](ai-setup.md) readable only by the backend
identity and administrators. Do not put passwords or tokens on the command
line. Keep the same database for upgrades and protect backups.

Run the following under the backend account, using the actual path of
its Python installation. Keep this process running separately from IIS.

```powershell
python.exe -B -X utf8 C:\Apps\AOD\run.py --port 8791 --config C:\AOD-private\public.json --require-public-origin https://aod.example.org
```

The last option stops startup if the settings are local or have a different
origin. For unattended startup, use Task Scheduler with an **At startup**
trigger, the same account and arguments, absolute paths to Python and the
config, and Java on the account's PATH. Disable the execution time limit,
allow restart on failure and prevent overlapping instances.

## 2. Configure a dedicated HTTPS site

Install [URL Rewrite 2.1](https://www.iis.net/downloads/microsoft/url-rewrite)
and [Application Request Routing 3](https://www.iis.net/downloads/microsoft/application-request-routing)
on the IIS server. In IIS Manager enable the [ARR proxy](https://learn.microsoft.com/en-us/iis/extensions/url-rewrite-module/reverse-proxy-with-url-rewrite-v2-and-application-request-routing),
preserve the original Host header and set a timeout of at least two minutes.
Allow the [URL Rewrite server variable](https://learn.microsoft.com/en-us/iis/extensions/url-rewrite-module/setting-http-request-headers-and-iis-server-variables)
`HTTP_X_REAL_IP`. The template replaces it with the direct peer address.
Use this configuration where the browser connects directly to IIS.

These ARR options affect the whole IIS server. On a shared server, check
existing applications first. On a new dedicated server the equivalent
commands from an administrator PowerShell prompt are below. Add the
server variable only if it is absent.

```powershell
$appcmd = "$env:SystemRoot\System32\inetsrv\appcmd.exe"
& $appcmd set config -section:system.webServer/proxy /enabled:true /preserveHostHeader:true /timeout:00:02:00 /commit:apphost
& $appcmd set config -section:system.webServer/rewrite/allowedServerVariables "/+[name='HTTP_X_REAL_IP']" /commit:apphost
```

Generate the proxy root using the same origin and backend port.

```powershell
C:\Apps\AOD\deploy\iis\New-AodSiteRoot.ps1 -Destination C:\inetpub\AOD-proxy -PublicOrigin https://aod.example.org -BackendPort 8791
```

Create an IIS site pointing to that new directory. Set a valid HTTPS
certificate and binding for the exact hostname and port. Use an application
pool with **No Managed Code**, **Anonymous Authentication** enabled and
Windows Authentication disabled. IIS should pass through AOD's JSON errors.
Do not publish the loopback port. Keep request bodies, cookies and
credentials out of proxy logs. Configure traffic limits at the proxy.

## 3. Verify access

Visit the HTTPS origin in a private browser window. Open a submission,
edit it, run a check and inspect an explanation preview without signing
in. Verify that guests cannot send, registration accepts the configured
answer and sign-out revokes the session. With an empty provider list,
the POST below should return HTTP 401 and a JSON message without any
provider traffic. The private configuration path should return 404.

```powershell
curl.exe -i https://aod.example.org/api/explain -H "Origin: https://aod.example.org" -H "Content-Type: application/json" -d "{}"
curl.exe -i https://aod.example.org/aod.config.json
```

Add enabled models and credentials to the private config and restart the
backend when ready. Only AI generation requires an account. An IIS 502
usually means the backend is unavailable. For 500.50 check the permitted
server variable, for 500.19 check the IIS modules and section delegation,
and for 403 compare the original Host and Origin with the public profile.
