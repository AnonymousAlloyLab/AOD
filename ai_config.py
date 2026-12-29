"""Read administrator-controlled AI settings once, never from a browser request."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from explanations import MODEL_CATALOG, ExplanationError

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT/'aod.config.json'
SOL = 'gpt-6.2-sol'
_BUILTINS = {
    'openai': ('OpenAI', 'openai', None),
    'anthropic': ('Anthropic', 'anthropic', None),
    'gemini': ('Gemini', 'gemini', None),
    'deepseek': ('DeepSeek', 'compatible', 'https://api.deepseek.com'),
}
_LABELS = {mid: label for models in MODEL_CATALOG.values() for mid, label in models.items()}

# Examples only. Custom gateways still require an explicit HTTPS URL and
# server credential in the user's configuration, even for local deployments.
_GATEWAY_EXAMPLES = {
    'kimi': ('Kimi', 'https://api.moonshot.ai/v1'),
    'mistral': ('Mistral', 'https://api.mistral.ai/v1'),
    'zai': ('Z.ai', 'https://api.z.ai/api/paas/v4'),
    'qwen': ('Qwen', 'https://workspace.example.invalid/compatible-mode/v1'),
    'grok': ('Grok', 'https://api.grok.com/v1'),
}


def catalog_config():
    """Build a copyable local template without reading config files or keys."""
    providers = {}
    for key, models in MODEL_CATALOG.items():
        entry = {'token': '', 'models': list(models)}
        if key not in _BUILTINS:
            name, url = _GATEWAY_EXAMPLES[key]
            entry.update(enabled=False, name=name, base_url=url)
        providers[key] = entry
    return {'deployment': 'local', 'providers': providers}


@dataclass(frozen=True)
class Model:
    id: str
    label: str
    provider: str
    upstream: str
    protocol: str
    base_url: str | None
    token: str = field(repr=False)

    def menu_item(self):
        return dict(id=self.id, label=self.label, provider=self.provider,
                    managed=bool(self.token), compatible=self.protocol == 'compatible')

    def credential(self, supplied):
        if self.token:
            if supplied is not None:
                raise ExplanationError('This model uses a server key. Refresh the explanation dialog.', 400)
            return self.token
        # Local BYOK is restricted to named providers with fixed HTTPS destinations.
        prefixes = {'OpenAI': ('sk-',), 'Gemini': ('AIza', 'AQ.'), 'Anthropic': ('sk-ant-',),
                    'DeepSeek': ('sk-',)}
        if (not supplied or not re.fullmatch(r'[A-Za-z0-9._-]{16,512}', supplied)
                or not supplied.startswith(prefixes[self.provider])):
            raise ExplanationError('Enter your '+self.provider+' API key for this model.', 400)
        return supplied


@dataclass(frozen=True)
class Config:
    origin: str
    models: dict[str, Model]
    account_db: Path | None = None
    question: str = ''
    answers: tuple = field(default=(), repr=False)
    daily_limit: int = 20

    @property
    def default_model(self):
        available = [m for m in self.models.values() if m.token] or list(self.models.values())
        for m in available:
            if m.protocol == 'openai' and m.upstream == SOL:
                return m.id
        return available[0].id if available else None


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _object(value, allowed):
    _require(isinstance(value, dict) and value.keys() <= allowed,
             'Unknown or malformed AI configuration setting.')
    _require(type(value.get('enabled', True)) is bool, 'Use true or false for enabled.')
    return value


def _url(value, *, origin=False):
    error = 'Use a valid HTTPS public origin.' if origin else 'Use an HTTPS base_url without credentials or a query.'
    _require(isinstance(value, str) and re.fullmatch(r'https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9_./~-]*)?', value), error)
    parsed = urlsplit(value)
    _require(parsed.hostname and parsed.port != 0 and '..' not in parsed.path, error)
    if origin:
        _require(parsed.path in ('', '/'), error)
        return 'https://' + parsed.hostname + (f':{parsed.port}' if parsed.port not in (None,443) else '')
    return value.rstrip('/')


def _token(provider, parent):
    token = provider.get('token', '')
    path = provider.get('token_file', '')
    _require(isinstance(token, str) and isinstance(path, str) and not (token and path),
             'Set either token or token_file for each AI provider.')
    if path:
        try:
            token = (parent / Path(path).expanduser()).read_text(encoding='utf-8-sig').strip()
        except (OSError, UnicodeError):
            raise ValueError('Cannot read an AI token_file.') from None
        _require(token, 'An AI token_file is empty.')
    _require(not token or re.fullmatch(r'[!-~]{1,4096}', token), 'Invalid AI token format.')
    return token


def _models(providers, parent, public):
    _require(isinstance(providers, dict), 'Set providers to an object.')
    models = {}
    for key, entry in providers.items():
        _require(re.fullmatch(r'[a-z][a-z0-9_-]{0,47}', key), 'Invalid provider identifier.')
        allowed = {'enabled','models','token','token_file'}
        custom = key not in _BUILTINS
        _object(entry, allowed | ({'name','base_url'} if custom else set()))
        if not entry.get('enabled', True):
            continue
        if custom:
            name = entry.get('name', key)
            _require(isinstance(name, str) and 1 <= len(name.strip()) <= 60, 'Invalid provider name.')
            protocol, url = 'compatible', _url(entry.get('base_url'))
        else:
            name, protocol, url = _BUILTINS[key]
        token = _token(entry, parent)
        _require(not custom or token, 'A custom gateway requires a configured token.')
        _require(isinstance(entry.get('models'), list), 'Specify a list of models for each provider.')
        for item in entry['models']:
            if isinstance(item, str):
                item = {'id': item}
            _object(item, {'enabled','id','label','model'})
            if not item.get('enabled', True):
                continue
            mid = item.get('id')
            upstream = item.get('model', mid)
            for value in (mid, upstream):
                _require(isinstance(value, str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,159}', value),
                         'Specify a valid model ID.')
            if protocol == 'gemini':
                _require(re.fullmatch(r'[a-zA-Z0-9._-]+', upstream), 'Invalid Gemini model name.')
            label = item.get('label', _LABELS.get(upstream, upstream))
            _require(isinstance(label, str) and 1 <= len(label.strip()) <= 160, 'Invalid model label.')
            _require(mid not in models, 'Duplicate model ID. Use a unique id for each model.')
            if token or not public:
                models[mid] = Model(mid, label, name, upstream, protocol, url, token)
    return models


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), 'Repeated field in AI configuration.')
    return result


def _default_db(origin):
    site = urlsplit(origin).netloc
    if os.name == 'nt':
        # A prefix avoids Windows device names. An underscore cannot appear
        # in an accepted hostname, so a nonstandard port stays unambiguous.
        root = os.environ.get('LOCALAPPDATA') or Path.home()/'AppData'/'Local'
        return Path(root)/'AOD'/('site-' + site.replace(':', '_'))/'accounts.sqlite3'
    return Path.home()/'.local'/'state'/'aod'/site/'accounts.sqlite3'


def load_config(path=None):
    if path is None:
        path = DEFAULT_CONFIG if DEFAULT_CONFIG.exists() else ROOT/'aod.config.example.json'
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=_unique)
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError('Cannot read the AI configuration as UTF-8 JSON.') from None
    _object(raw, {'deployment','public_origin','account_db','verification','daily_ai_limit','providers'})
    mode = raw.get('deployment')
    _require(mode in ('local','public'), 'Choose local or public deployment.')
    models = _models(raw.get('providers'), path.parent, mode == 'public')
    if mode == 'local':
        return Config('', models)
    origin = _url(raw.get('public_origin'), origin=True)
    verification = _object(raw.get('verification', {}), {'question','answers'})
    question, answers = verification.get('question'), verification.get('answers')
    _require(isinstance(question, str) and question.strip() and isinstance(answers, list) and answers
             and all(isinstance(a, str) and 1 <= len(a.strip()) <= 256 for a in answers),
             'Set a registration question and accepted answers for public deployment.')
    daily = raw.get('daily_ai_limit', 20)
    _require(type(daily) is int and 0 < daily < 2**63, 'Set a positive daily_ai_limit.')
    if 'account_db' in raw:
        db = raw['account_db']
        _require(isinstance(db, str) and db.strip(), 'Set an account_db path.')
        db = path.parent / Path(db).expanduser()
    else:
        db = _default_db(origin)
    return Config(origin, models, db, question, tuple(answers), daily)


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='AOD model configuration examples')
    parser.add_argument('--list-models', action='store_true',
                        help='Print a key-free JSON template for the full model catalog.')
    if parser.parse_args().list_models:
        print(json.dumps(catalog_config(), indent=2))
    else:
        parser.print_help()
