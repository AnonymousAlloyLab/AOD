# AI access and deployment

AOD starts in **local** mode. Only **Send** in an explanation dialog
calls a provider. Nothing is sent automatically when a token is present,
a user signs in, or a diagram changes.

| Action | Local | Public |
| --- | --- | --- |
| Browse, edit, answer, save, run the solver and inspect recovery | Open | Open |
| Open an explanation, read the summary and inspect the request | Open | Open |
| Select a model and inspect the teaching instructions | Open | Open |
| Send an AI request | Configured key or personal key, no account | Signed-in user, site key |

## Configure a local installation

On a fresh checkout or in the extracted app, copy the [blank template](../aod.config.example.json)
to **`aod.config.json`** in the repository root. Keep existing private
settings if the file already exists.

On Windows use PowerShell in a private user directory.

```powershell
if (-not (Test-Path .\aod.config.json)) {
    Copy-Item .\aod.config.example.json .\aod.config.json
}
```

On Linux or macOS use the shell.

```sh
umask 077
cp -n aod.config.example.json aod.config.json
chmod 600 aod.config.json
```

Edit only the private copy. Inside each provider, set `token` to the API
key, or replace it with `token_file` pointing to a one-line key file. A
relative path starts at the configuration directory. Absolute paths and
`~/` work too. On Windows use forward slashes in JSON paths or double each
backslash. Restart AOD after changes. Use `.\run.cmd --config PATH` on
Windows or `sh run.sh --config PATH` on Linux and macOS to
select a different private file. With no private file the local server
loads the blank template.

This minimal configuration uses one OpenAI key and two models.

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

Open **Explain example**. With a configured OpenAI key,
[GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)
is selected first when enabled. Otherwise AOD selects the first enabled
model with a configured key. When every key is blank, Sol is the initial
choice if available. You can always switch models before sending.

The local dialog asks for a key only when its named provider lacks one.
It remembers typed keys separately in the tab. **Forget keys** or
reloading clears them. Keys in the configuration stay on the server.
Git ignores the private root file. Avoid committing tokens, private
configuration copies, databases or their backups.

## Choose providers and models

Each provider's `models` array is an allowlist. Remove a model or use
`{"id":"gpt-6-luna","enabled":false}` to turn it off. Set
`"enabled":false` on the provider to disable all its models. An empty
`providers` object leaves summaries available with AI requests disabled.

| Provider entry | API | Example model ID |
| --- | --- | --- |
| `openai` | [Responses with structured output](https://developers.openai.com/api/docs/guides/structured-outputs) | `gpt-6.2-sol` |
| `anthropic` | [Messages with structured output](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) | [`claude-haiku-5-5`](https://platform.claude.com/docs/en/models/overview) |
| `gemini` | [Generate Content with structured output](https://ai.google.dev/gemini-api/docs/structured-output) | `gemini-helium` |
| `deepseek` | [Chat Completions with JSON output](https://api-docs.deepseek.com/guides/json_mode) | [`deepseek-flash`](https://api-docs.deepseek.com/quick_start/pricing/) |

Check model availability for your provider account. For another
OpenAI-compatible gateway, add an entry like this **inside** `providers`.
Replace the example address and model with the gateway's values.

```json
{
  "school": {
    "name": "School AI",
    "base_url": "https://gateway.example.org/v1",
    "token_file": "~/.config/aod/school.txt",
    "models": [
      {"id": "school-tutor", "model": "vendor/model-name", "label": "Tutor"}
    ]
  }
}
```

AOD appends `/chat/completions` to the HTTPS base URL. The service must
support bearer authentication, system and user messages, and
`response_format` with `type` set to `json_object`. The model's `id` is
unique across the menu. The optional `model` sets its upstream name and
`label` sets the text in the menu. Custom gateways require a configured
key. Never put credentials in a URL. Only use a gateway you trust with
the [example data](https://github.com/AnonymousAlloyLab/AOD/blob/main/docs/explanations.md#what-leaves-the-computer).

## Enable public AI sign-in

Use a separate private configuration on the public host. Keep the enabled
providers and credentials, then change these top-level settings.

| Setting | What to supply |
| --- | --- |
| `deployment` | `"public"` |
| `public_origin` | The exact HTTPS origin, for example `"https://aod.example.org"`, with any nonstandard port and no path |
| `verification.question` | One plain-language question written for your audience |
| `verification.answers` | An array of accepted strings, including any spelling variants |
| `daily_ai_limit` | Positive number of sends per account, default 20 per UTC day |
| `account_db` | Optional private SQLite file. Defaults to `~/.local/state/aod/<host>/accounts.sqlite3` on Linux and macOS or `%LOCALAPPDATA%/AOD/site-<host>[_<port>]/accounts.sqlite3` on Windows |

Use a question that a newcomer can answer without knowing Alloy. For
example, ask “Which word in ‘red, seven, square’ names a color?” and
accept `["red"]`. Choose your own question and answers before deployment.
AOD trims surrounding spaces and ignores letter case. It sends the question
to the browser and checks answers on the server.

Only providers with configured keys appear on the public site. Guest
requests to `POST /api/explain` return HTTP 401. The preview endpoint and
all non-AI features stay open. The server reserves a send immediately
before contacting the provider. Failed provider calls also count toward
the daily limit. One user can have several sessions sharing that limit.

![Public registration inside the explanation dialog on a phone](screenshots/ai-register.png)

A new user opens **Explain example**, chooses **Create account**, and
enters a username, password and answer. Registration signs them in.
They still choose **Send** separately. **Sign out** revokes the current
session. Sessions expire after 12 hours. Reopening an explanation lets
the user sign back in without discarding the exercise.

### Host behind HTTPS

For [Windows IIS](iis.md), use the packaged proxy template and a dedicated
account directory on local NTFS. Let AOD create the directory.

Run AOD as a dedicated unprivileged user with a private configuration
and a persistent, owner-only account directory. Keep the app bound to
`127.0.0.1`. Put a TLS reverse proxy on the same host in front of it.
Never expose the local profile, serve the repository as static files,
or publish the Python listener directly. Python documents the
[limitations of its built-in HTTP server](https://docs.python.org/3/library/http.server.html).

For a site where [Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)
receives connections directly, a minimal Caddyfile looks like this.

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

Preserve the browser's Host and Origin headers. Replace any incoming
`X-Real-IP` with the trusted client address. AOD limits sign-in and
registration attempts by address and username. Disable logging of
request bodies and credentials. Configure connection and request-rate
limits at the proxy, and spend limits with each provider. A static
question deters some automated signups but a bot can answer it.

The database contains usernames, salted [scrypt password hashes](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#scrypt),
session digests, throttle counters and daily usage. Protect the database
and its backups. The browser receives an opaque [session cookie](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
with `Secure`, `HttpOnly` and `SameSite=Strict`. There is no email
collection or self-service password reset.

Before opening the site, check that a private browser window can browse,
edit, answer and inspect previews as a guest. Register a test account,
sign out, and verify the send action is unavailable. The automated
[account browser test](https://github.com/AnonymousAlloyLab/AOD/blob/main/tests/account-browser.cjs) exercises both
profiles with a simulated HTTPS proxy and offline provider.
