"""Create a new private Docker Space. Never replace an existing repository."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
from urllib.parse import urlparse, parse_qs

from cryptography.fernet import Fernet
from huggingface_hub import HfApi


def settings_for_release(path):
    required = {'DATABASE_URL', 'RESEND_API_KEY', 'MAIL_DEFAULT_SENDER', 'RECRUITER_EMAILS'}
    allowed = required | {'GENAI_API_KEY', 'GEMINI_MODEL', 'STRIPE_SECRET_KEY', 'STRIPE_PRICE_ID',
                          'WORKSPACE_INTEGRATIONS', 'FREE_JOB_LIMIT', 'RESUME_BUCKET', 'AWS_ACCESS_KEY_ID',
                          'AWS_SECRET_ACCESS_KEY', 'AWS_DEFAULT_REGION'}
    values = {}
    if path:
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise SystemExit('Use a private settings file with permissions 0600.')
        values = json.loads(path.read_text())
    settings = {key: values.get(key) or os.getenv(key) for key in allowed}
    missing = sorted(key for key in required if not settings[key])
    if missing:
        raise SystemExit('Missing settings: ' + ', '.join(missing))
    uri = urlparse(settings['DATABASE_URL'])
    if (uri.scheme not in ('postgres', 'postgresql') or uri.port not in (443, 8080)
            or parse_qs(uri.query).get('sslmode') != ['verify-full']):
        raise SystemExit('Use a TLS-verified PostgreSQL endpoint on port 443 or 8080.')
    return {k: v for k, v in settings.items() if v}


def files_to_ship(root):
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split(chr(0))
    files = [f for f in tracked if f in {'README.md', 'LICENSE', 'Dockerfile', '.dockerignore',
             'requirements.txt', 'requirements-semantic.txt', 'run.py', 'start.sh'}
             or (f.startswith('app/assets/') and f.endswith(('.js','.css','.svg','.woff2','.txt')))
             or (f.startswith(('app/', 'migrations/')) and f.endswith(('.py', '.html', '.mako', '.ini')))]
    if not {'Dockerfile','app/maintenance.py','app/worker.py','app/assets/portal.css','app/pdf_filter.py'} <= set(files):
        raise SystemExit('Use the committed release checkout.')
    if any((root/f).is_symlink() for f in files):
        raise SystemExit('Refusing symlinks in deployment files.')
    return files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('name', help='New Space under the signed-in Hugging Face account')
    parser.add_argument('--production', action='store_true')
    parser.add_argument('--settings', type=Path)
    parser.add_argument('--key-backup', type=Path, help='New private file outside Git for generated keys')
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    files = files_to_ship(root)
    settings = {'SECRET_KEY': secrets.token_urlsafe(48)}
    generated = {}
    if args.production:
        settings.update(settings_for_release(args.settings))
        generated = dict(SECRET_KEY=settings['SECRET_KEY'], DATA_KEY=Fernet.generate_key().decode(),
                         MONITOR_TOKEN=secrets.token_urlsafe(40))
        if not args.key_backup or args.key_backup.resolve().is_relative_to(root):
            parser.error('Specify --key-backup outside the checkout. Protect this file for disaster recovery.')
        settings.update(generated)
    api = HfApi()
    repo = api.whoami()['name'] + '/' + args.name
    if generated:
        with open(args.key_backup, 'x', opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            json.dump(generated, f)
    url = api.create_repo(repo_id=repo, repo_type='space', space_sdk='docker',
                          private=True, exist_ok=False,
                          space_secrets=[dict(key=k, value=v) for k, v in settings.items()],
                          space_variables=[dict(key='FLASK_ENV', value='production' if args.production else 'demo')])
    print(url)
    api.upload_folder(repo_id=repo, repo_type='space', folder_path=root,
                      allow_patterns=files, commit_message='Deploy AI Recruit Pro')


if __name__ == '__main__':
    main()
