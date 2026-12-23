"""Server configuration tests never load the operator's private settings."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ai_config import ROOT, SOL, load_config
from explanations import ExplanationError


class AIConfigTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)/'config.json'

    def config(self, providers, **options):
        data = {'deployment': 'local', 'providers': providers, **options}
        self.path.write_text(json.dumps(data))
        return load_config(self.path)

    def test_public_template_has_no_tokens_and_sensible_local_defaults(self):
        config = load_config(ROOT/'aod.config.example.json')
        self.assertEqual(config.default_model, SOL)
        self.assertFalse(config.origin)
        self.assertTrue(all(not m.token for m in config.models.values()))
        self.assertEqual({m.provider for m in config.models.values()}, {'OpenAI','Gemini','DeepSeek','Anthropic'})
        for mid, prefix in [('claude-haiku-5-5','sk-ant-'), ('deepseek-flash','sk-')]:
            key = prefix+'placeholder-only'
            self.assertEqual(config.models[mid].credential(key), key)
        self.assertIsNone(self.config({}).default_model)

    def test_priority_respects_available_keys_and_explicit_exclusions(self):
        (self.path.parent/'secret').write_text('fixture-value\n')
        providers = {
            'gemini': {'token_file': 'secret', 'models': ['gemini-helium']},
            'openai': {'models': ['gpt-6-luna', SOL]},
        }
        config = self.config(providers)
        self.assertEqual(config.default_model, 'gemini-helium')
        self.assertEqual(config.models['gemini-helium'].credential(None), 'fixture-value')
        providers['openai']['token'] = 'another-placeholder'
        self.assertEqual(self.config(providers).default_model, SOL)
        providers['openai']['models'][1] = {'id': SOL, 'enabled': False}
        config = self.config(providers)
        self.assertNotIn(SOL, config.models)
        self.assertNotIn('fixture-value', repr(config))

    def test_utf8_bom_from_windows_editors(self):
        (self.path.parent / 'private example').write_bytes(b'\xef\xbb\xbffixture-value\r\n')
        data = {'deployment': 'local', 'providers': {'openai': {
            'token_file': 'private example', 'models': [SOL]}}}
        self.path.write_text(json.dumps(data), encoding='utf-8-sig')
        self.assertEqual(load_config(self.path).models[SOL].credential(None), 'fixture-value')

    def test_default_database_separates_origins_and_accepts_custom_paths(self):
        options = dict(deployment='public', public_origin='https://host.test:8744',
                       verification={'question':'Example?', 'answers':['fixture-answer']})
        first = self.config({}, **options).account_db
        self.assertTrue(first.is_absolute())
        self.assertEqual(first.name, 'accounts.sqlite3')
        self.assertEqual(first.parent.name, 'site-host.test_8744' if os.name == 'nt' else 'host.test:8744')
        custom = self.config({}, account_db='private state/test.db', **options).account_db
        self.assertEqual(custom, self.path.parent / 'private state' / 'test.db')
        options['public_origin'] = 'https://host.test'
        self.assertNotEqual(first, self.config({}, **options).account_db)

    def test_custom_gateway_alias_and_credentials_are_server_only(self):
        entry = {'name':'Teaching AI','base_url':'https://gateway.example.com/v1/',
                 'token':'fixture-value','models':[{'id':'tutor','model':'vendor/abc','label':'Tutor'}]}
        config = self.config({'school':entry})
        model = config.models['tutor']
        self.assertEqual(model.menu_item(), dict(id='tutor', label='Tutor', provider='Teaching AI',
                                                 managed=True, compatible=True))
        self.assertEqual((model.protocol,model.base_url,model.upstream),
                         ('compatible','https://gateway.example.com/v1','vendor/abc'))
        with self.assertRaises(ExplanationError):
            model.credential('another-key')
        for url in ['http://bad.test','https://example.org/?token=test','https://host@other.test',
                    'https://host#fragment', 'https://host/../path', 'https://host\n']:
            with self.assertRaises(ValueError):
                self.config({'school':dict(entry,base_url=url)})

    def test_only_valid_public_settings_can_start_the_public_server(self):
        options = dict(deployment='public',public_origin='https://demo.test',
                       verification={'question':'Example?', 'answers':['fixture-answer']})
        for change in [dict(public_origin=''),dict(public_origin='http://demo.test'),
                       dict(public_origin='https://demo.test/path'),dict(verification={}),
                       dict(daily_ai_limit=0),dict(deployment='typo')]:
            with self.assertRaises(ValueError):
                self.config({},**{**options,**change})
        config = self.config({'openai':{'models':[SOL]}},**options)
        self.assertEqual(config.models,{})
        self.assertNotIn('fixture-answer',repr(config))

    def test_invalid_provider_fails_closed_without_printing_secrets(self):
        for provider in [
            {'openai':{'models':[SOL,SOL]}},
            {'openai':{'models':[SOL], 'base_url':'https://other.test'}},
            {'openai':{'models':[SOL], 'token':'fixture-value','token_file':'also-set'}},
            {'openai':{'models':[SOL], 'token_file':'missing'}},
            {'openai':{'models':[SOL], 'token':'fixture-value\nother'}},
            {'gemini':{'models':['foo/bar']}},
            {'gateway':{'models':['tutor'],'base_url':'https://example.org'}},
        ]:
            with self.assertRaises(ValueError) as caught:
                self.config(provider)
            self.assertNotIn('fixture-value',str(caught.exception))
        self.path.write_text('{"deployment":"local","deployment":"public"}')
        with self.assertRaises(ValueError):
            load_config(self.path)
