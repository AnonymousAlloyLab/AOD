"""Private, temporary signing material for a trusted macOS release runner."""
from base64 import b64decode
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID

FIELDS = ('MACOS_CERTIFICATE_P12_BASE64', 'MACOS_CERTIFICATE_PASSWORD', 'APPLE_TEAM_ID',
          'ASC_KEY_P8_BASE64', 'ASC_KEY_ID', 'ASC_ISSUER_ID')


def take_credentials(distribution):
    # Never pass key material to build tools, the mounted app, or its subprocesses.
    values = {name: os.environ.pop(name, '') for name in FIELDS}
    if not distribution:
        return None
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise ValueError('Missing release secrets: '+', '.join(missing))
    for name in ('APPLE_TEAM_ID', 'ASC_KEY_ID'):
        if not re.fullmatch('[A-Z0-9]{10}', values[name]):
            raise ValueError('Invalid '+name)
    UUID(values['ASC_ISSUER_ID'])
    return values


def private_command(*args):
    # security accepts passwords as arguments. In particular, don't log command
    # lines or propagate CalledProcessError objects containing those arguments.
    proc = subprocess.run(args, capture_output=True)
    if proc.returncode:
        raise RuntimeError(f'{args[0]} {args[1]} failed with status {proc.returncode}')
    return proc.stdout.decode()


@contextmanager
def identity(credentials):
    """Import only on a disposable signing host. Do not change default trust settings."""
    with TemporaryDirectory(prefix='aod-identity-') as tmp:
        folder = Path(tmp)
        keychain = str(folder/'signing.keychain-db')
        password = secrets.token_urlsafe(32)
        cert = folder/'developer.p12'
        cert.write_bytes(b64decode(''.join(credentials['MACOS_CERTIFICATE_P12_BASE64'].split()),
                                   validate=True))
        security = '/usr/bin/security'
        private_command(security, 'create-keychain', '-p', password, keychain)
        try:
            private_command(security, 'set-keychain-settings', '-lut', '7200', keychain)
            private_command(security, 'unlock-keychain', '-p', password, keychain)
            private_command(security, 'import', cert, '-k', keychain, '-P',
                            credentials['MACOS_CERTIFICATE_PASSWORD'], '-T', '/usr/bin/codesign')
            cert.unlink()
            private_command(security, 'set-key-partition-list', '-S', 'apple-tool:,apple:,codesign:',
                            '-s', '-k', password, keychain)
            identities = private_command(security, 'find-identity', '-v', '-p', 'codesigning', keychain)
            matches = re.findall(r'([0-9A-F]{40}) "Developer ID Application: [^"\n]+ \('
                                 +credentials['APPLE_TEAM_ID']+r'\)"', identities)
            if len(matches) != 1:
                raise ValueError('Expected one valid Developer ID Application identity for the team')
            yield ['--sign', matches[0], '--keychain', keychain, '--timestamp']
        finally:
            private_command(security, 'delete-keychain', keychain)


def check_log(result, log, digest):
    if (not result.get('id') or result.get('status') != 'Accepted' or log.get('status') != 'Accepted'
            or log.get('jobId') != result.get('id') or log.get('sha256') != digest
            or any(issue.get('severity') == 'error' for issue in log.get('issues') or [])):
        raise ValueError('Apple did not confirm acceptance of this exact disk image')


def notarize(image, credentials):
    with TemporaryDirectory(prefix='aod-notary-') as tmp:
        key = Path(tmp)/'key.p8'
        key.write_bytes(b64decode(''.join(credentials['ASC_KEY_P8_BASE64'].split()), validate=True))
        auth = ['--key', key, '--key-id', credentials['ASC_KEY_ID'],
                '--issuer', credentials['ASC_ISSUER_ID']]
        digest = sha256(image.read_bytes()).hexdigest()
        result = json.loads(private_command('xcrun', 'notarytool', 'submit', image,
                                            *auth, '--wait', '--output-format', 'json'))
        submission = str(UUID(result['id']))
        print('Apple submission', submission, result.get('status'), flush=True)
        log = json.loads(private_command('xcrun', 'notarytool', 'log', submission, *auth))
        for issue in log.get('issues') or []:
            print(issue.get('severity'), issue.get('path'), issue.get('message'))
        check_log(result, log, digest)
    subprocess.run(['xcrun', 'stapler', 'staple', image], check=True)
    subprocess.run(['xcrun', 'stapler', 'validate', image], check=True)
    subprocess.run(['spctl', '--assess', '-vv', '--type', 'open',
                    '--context', 'context:primary-signature', image], check=True)
