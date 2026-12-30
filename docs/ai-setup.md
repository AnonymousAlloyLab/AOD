# AI explanations and sign-in

Open **Explain example** or **Explain question** to read a summary and
inspect [what the provider would receive](https://github.com/AnonymousAlloyLab/AOD/blob/v1.2.0/docs/explanations.md#what-leaves-the-computer).
Only **Send to …** contacts the provider and may incur a charge. Browsing,
editing, answering questions, solving and previews stay open to everyone.

| Where you run AOD | How to send an explanation request |
| --- | --- |
| Local (default) | Select a model and enter a personal key if prompted. No account needed. |
| Public HTTPS site | Sign in or create an account. AOD uses the site's key. |

For a one-off local request, enter your key in the dialog. AOD forwards it
to the selected provider. **Forget keys** or reloading the tab clears saved
keys from that tab.

## Configure a local installation

To reuse a server key, copy the [blank template](../aod.config.example.json)
to `aod.config.json` beside `run.py`. Skip the copy if the file exists.
Keep it private and edit only that copy.

**Windows PowerShell** in a private user folder

```powershell
if (-not (Test-Path .\aod.config.json)) {
    Copy-Item .\aod.config.example.json .\aod.config.json
}
```

**Linux or macOS**

```sh
umask 077
cp -n aod.config.example.json aod.config.json
chmod 600 aod.config.json
```

Set a provider's `token` or use `token_file` for a one-line key file.
Relative paths start at the config folder. Absolute paths and `~/` also
work. Use forward slashes in Windows JSON paths. This example enables
two models with one OpenAI key.

```json
{
  "deployment": "local",
  "providers": {
    "openai": {
      "token_file": "~/.config/aod/openai.txt",
      "models": ["gpt-6.2-sol", "gpt-6.1-terra"]
    }
  }
}
```

Restart AOD after changes. To keep the file outside the app, run
`.\run.cmd --config PATH` or `sh run.sh --config PATH` with its full path.
The root `aod.config.json` is Git-ignored. Keep all credentials and private
copies out of version control.

## Choose providers and models

The template lists OpenAI, Anthropic, Gemini and DeepSeek. Keep the model
IDs your account supports in each `models` list. With an OpenAI key,
**GPT-6.2 Sol** is the default when enabled. Otherwise AOD prefers the
first model with a configured key. With no keys, local mode offers Sol
first if available.

Disable a provider with `"enabled": false` or a single model with
`{"id":"gpt-6-luna","enabled":false}`. Use `"providers": {}` to keep
summaries and disable all provider calls.

### Browse the model catalog

From the AOD folder, run `python -B ai_config.py --list-models` (or use
`python3`). This prints a **local** JSON example with empty keys. The command
uses the bundled catalog and never reads your private config or contacts a
provider. It lists text models and aliases for structured explanations.
Availability varies by account and region.

Copy the IDs you want into the corresponding provider's `models` array in
your private JSON, keeping your existing settings. For example, this array
offers two choices under `providers.anthropic.models`.

```json
[
  "claude-haiku-5-5",
  {"id": "tutor", "model": "claude-sonnet-5-6", "label": "Tutor"}
]
```

Plain IDs get a display name from the catalog. You can also use new model
IDs directly. Unlisted IDs appear verbatim unless you supply a `label`.
Keep menu IDs unique across providers. Restart AOD to apply changes.

The five extra gateways in the example start disabled. For each one you
want, confirm the HTTPS address, configure a server-side `token_file` and
set `enabled` to `true`. For Qwen, replace the `.invalid` address with the
[endpoint for your workspace and region](https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions).
On a public site, keep the public deployment and account settings intact.

<details>
<summary>Provider references for model IDs and JSON support</summary>

Built-in providers include [OpenAI](https://developers.openai.com/api/docs/models/all),
[Anthropic](https://platform.claude.com/docs/en/about-claude/model-deprecations),
[Gemini](https://ai.google.dev/gemini-api/docs/models) and
[DeepSeek](https://api-docs.deepseek.com/quick_start/pricing).

Gateway examples cover [Kimi](https://platform.kimi.ai/docs/api/models-overview),
[Mistral](https://docs.mistral.ai/models),
[Z.ai](https://docs.z.ai/api-reference/llm/chat-completion),
[Qwen](https://www.alibabacloud.com/help/en/model-studio/qwen-structured-output)
and [Grok](https://docs.grok.com/developers/models/grok-4.7).

</details>

<details>
<summary>Connect another OpenAI-compatible gateway</summary>

Edit `my_gateway` in the template copy. Enable it and set the HTTPS
`base_url`, a server key and a unique menu ID for each model. The optional
`model` sets the upstream name and `label` sets the menu text.

```json
{
  "enabled": true,
  "name": "School AI",
  "base_url": "https://gateway.example.org/v1",
  "token_file": "~/.config/aod/school.txt",
  "models": [{"id": "school-tutor", "model": "vendor/model-name", "label": "Tutor"}]
}
```

AOD appends `/chat/completions`. Use a trusted gateway that supports bearer
authentication, system and user messages, and JSON output via
`response_format` with type `json_object`. Keep credentials out of URLs.

</details>

## Enable public AI sign-in

For [Windows IIS](iis.md), start with the complete public config in the
deployment guide. For other hosts, make a separate private copy of the
template and set these fields.

| Setting | Value |
| --- | --- |
| `deployment` | `"public"` |
| `public_origin` | Exact HTTPS origin such as `"https://aod.example.org"`, including any nonstandard port and no trailing slash |
| `verification.question` | A short question your visitors can answer without knowing Alloy |
| `verification.answers` | Accepted strings such as `["red"]`. AOD ignores case and surrounding spaces. |
| `daily_ai_limit` | Positive integer per account, default 20. Resets at midnight UTC. Failed provider calls count. |
| `account_db` | Optional private SQLite path such as `"state/accounts.sqlite3"`, relative to the config folder |

Only models with configured keys appear publicly. With none, the dialog
shows the summary and hides account controls. With a model enabled, open
**Explain example** in a private window. Verify guests can read the preview.
Choose **Create account**, enter a username, password and answer, then
check that **Sign out** hides the send button again.

<details>
<summary>Registration, sessions and account storage</summary>

![Public registration in the explanation dialog](screenshots/ai-register.png)

Registration signs the user in. Sessions expire after 12 hours and share
the account's daily limit. Signing out revokes the current session. The
session cookie uses `Secure`, `HttpOnly` and `SameSite=Strict`. AOD stores
usernames, salted scrypt password hashes, session digests, attempt counters
and usage. It collects no email and offers no self-service password reset.

By default AOD creates `accounts.sqlite3` under
`~/.local/state/aod/<host[:port]>/` on Linux and macOS or
`%LOCALAPPDATA%/AOD/site-<host>[_<port>]/` on Windows. Keep the directory
private and persistent. Protect the database and backups during upgrades.

</details>

### Host behind HTTPS

Use a dedicated unprivileged account and a TLS reverse proxy on the same
host. Keep the [Python server](https://docs.python.org/3/library/http.server.html)
on loopback. Never expose local mode or serve app files directly. Start
the public profile with an explicit origin check, for example on Linux.

```sh
sh run.sh --config /etc/aod/public.json --require-public-origin https://aod.example.org
```

Preserve Host and Origin. Replace incoming `X-Real-IP` with the trusted
client address for login and registration limits. Keep credentials,
cookies and request bodies out of logs. Set proxy traffic limits and
provider budgets. Bots can answer a static registration question.

<details>
<summary>Example for Caddy receiving browser connections directly</summary>

Use this [reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)
with the default backend port and your own hostname.

```caddyfile
aod.example.org {
    request_body {
        max_size 1MB
    }
    reverse_proxy 127.0.0.1:8791 {
        header_up X-Real-IP {remote_host}
    }
}
```

</details>
