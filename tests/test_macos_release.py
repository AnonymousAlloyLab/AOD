"""Offline release guards. All simulated Apple responses and credentials are synthetic."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from deploy.macos import build, developer_id as apple


class ReleaseGuards(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.image = self.folder/'test.dmg'
        self.image.write_bytes(b'test')
        self.digest = sha256(self.image.read_bytes()).hexdigest()
        self.result = dict(status='Accepted', id=str(uuid4()))
        self.log = dict(status='Accepted', jobId=self.result['id'], sha256=self.digest, issues=None)
        self.values = dict.fromkeys(apple.FIELDS, 'dGVzdA==')
        self.values.update(APPLE_TEAM_ID='TEAM123456', ASC_KEY_ID='KEY1234567', ASC_ISSUER_ID=str(uuid4()))

    def test_wrong_input_fails_before_extraction(self):
        with patch.object(build, 'run') as run:
            for arch in build.INPUTS:
                with self.assertRaisesRegex(ValueError, 'Unexpected archive'):
                    build.stage(self.image, self.folder/'AOD.app', arch)
            run.assert_not_called()

    def test_missing_secrets_fail_before_build(self):
        for missing in apple.FIELDS:
            env = self.values.copy()
            del env[missing]
            with self.subTest(missing=missing), patch.dict(os.environ, env, clear=True), \
                    self.assertRaisesRegex(ValueError, missing):
                build.build(self.image, 'arm64', True)

    def test_no_credential_inheritance(self):
        for distribution in (True, False):
            with patch.dict(os.environ, self.values):
                values = apple.take_credentials(distribution)
                self.assertEqual(values, self.values if distribution else None)
                self.assertTrue(set(apple.FIELDS).isdisjoint(os.environ))

    def test_private_command_does_not_log_arguments(self):
        with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 1)), \
                self.assertRaisesRegex(RuntimeError, '^security import failed with status 1$'):
            apple.private_command('security', 'import', 'test-password')

    def test_requires_one_matching_distribution_identity_and_deletes_keychain(self):
        fingerprint = 'A'*40
        valid = f'1) {fingerprint} "Developer ID Application: Example (TEAM123456)"\n'
        for identity in (valid, '', valid*2, valid.replace('Application', 'Installer'),
                         valid.replace('TEAM', 'ELSE')):
            with self.subTest(identity=identity), patch.object(apple, 'private_command',
                                                              return_value=identity) as command:
                if identity == valid:
                    with apple.identity(self.values) as flags:
                        self.assertEqual(flags[:2], ['--sign', fingerprint])
                        self.assertIn('--timestamp', flags)
                else:
                    with self.assertRaisesRegex(ValueError, 'one valid'), apple.identity(self.values):
                        self.fail('Bad identity selected')
                self.assertEqual(command.call_args.args[1], 'delete-keychain')
                self.assertFalse(Path(command.call_args.args[2]).parent.exists())

    @patch('builtins.print', new=lambda *a, **kw: None)
    def test_rejected_or_mismatched_ticket_never_stapled(self):
        for log in (dict(self.log, status='Invalid'), dict(self.log, sha256='0'*64),
                    dict(self.log, jobId=str(uuid4())), dict(self.log, issues=[{'severity': 'error'}])):
            with self.subTest(log=log), patch.object(apple, 'private_command', side_effect=[
                    json.dumps(self.result), json.dumps(log)]), patch('subprocess.run') as run:
                with self.assertRaisesRegex(ValueError, 'acceptance'):
                    apple.notarize(self.image, self.values)
                run.assert_not_called()
        with self.assertRaises(ValueError):
            apple.check_log(dict(self.result, status='In Progress'), self.log, self.digest)

    @patch('builtins.print', new=lambda *a, **kw: None)
    def test_accepted_image_requires_staple_validation_and_gatekeeper(self):
        with patch.object(apple, 'private_command', side_effect=[
                json.dumps(self.result), json.dumps(self.log)]) as private, patch('subprocess.run') as run:
            apple.notarize(self.image, self.values)
            submit, log = private.call_args_list
            self.assertEqual(submit.args[:4], ('xcrun', 'notarytool', 'submit', self.image))
            self.assertIn('--wait', submit.args)
            self.assertEqual(log.args[2:4], ('log', self.result['id']))
            self.assertFalse(submit.args[submit.args.index('--key')+1].exists())
            self.assertEqual([call.args[0][:3] for call in run.call_args_list], [
                ['xcrun', 'stapler', 'staple'], ['xcrun', 'stapler', 'validate'], ['spctl', '--assess', '-vv']])
            for call in run.call_args_list:
                self.assertTrue(call.kwargs['check'])
                self.assertEqual(call.args[0][-1], self.image)

    def test_only_optional_platform_files_removed_from_alloy(self):
        for name in ('alloy.jar', 'dependencies.json'):
            shutil.copyfile(build.ROOT/'lib'/name, self.folder/name)
        jar = self.folder/'alloy.jar'
        before = sha256(jar.read_bytes()).hexdigest()
        build.java_only(self.folder)
        record = json.loads((self.folder/'dependencies.json').read_bytes())['alloy.jar']
        self.assertEqual(record['beforeMacPackagingSha256'], before)
        self.assertEqual(record['sha256'], sha256(jar.read_bytes()).hexdigest())
        with ZipFile(build.ROOT/'lib/alloy.jar') as full, ZipFile(jar) as staged:
            expected = {i.filename: i.CRC for i in full.infolist()
                        if not i.filename.startswith(('native/', 'META-INF/native/'))}
            self.assertLess(len(expected), len(full.namelist()))
            self.assertEqual(expected, {i.filename: i.CRC for i in staged.infolist()})
            self.assertIsNone(staged.testzip())
