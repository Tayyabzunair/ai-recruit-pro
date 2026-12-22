"""Create a NEW private Hugging Face Space. Never overwrite an existing Space."""
import argparse
import os
from pathlib import Path
import secrets
import subprocess
from urllib.parse import urlparse

from huggingface_hub import HfApi


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('name', help='New Space name under the signed-in account')
    parser.add_argument('--production', action='store_true')
    args = parser.parse_args()
    api = HfApi()
    repo = api.whoami()['name'] + '/' + args.name
    settings = {'SECRET_KEY': secrets.token_urlsafe(48)}
    if args.production:
        uri = os.environ.get('DATABASE_URL', '')
        parsed = urlparse(uri)
        if parsed.scheme not in ('postgres', 'postgresql') or parsed.port not in (443, 8080):
            parser.error('Set DATABASE_URL to a reachable PostgreSQL endpoint on 443 or 8080')
        settings['DATABASE_URL'] = uri
        if os.getenv('GENAI_API_KEY'):
            settings['GENAI_API_KEY'] = os.environ['GENAI_API_KEY']
    root = Path(__file__).resolve().parent
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split(chr(0))
    files = [f for f in tracked if f in {'README.md', 'LICENSE', 'Dockerfile', '.dockerignore',
             'requirements.txt', 'requirements-semantic.txt', 'run.py', 'start.sh'}
             or f.startswith('app/assets/') or (f.startswith(('app/', 'migrations/')) and f.endswith(('.py', '.html', '.mako', '.ini')))]
    if 'Dockerfile' not in files:
        parser.error('Run in the committed deployment checkout')
    url = api.create_repo(repo_id=repo, repo_type='space', space_sdk='docker',
                          private=True, exist_ok=False,
                          space_secrets=[dict(key=k, value=v) for k, v in settings.items()],
                          space_variables=[dict(key='FLASK_ENV', value='production' if args.production else 'demo')])
    print(url)
    api.upload_folder(repo_id=repo, repo_type='space', folder_path=root,
                      allow_patterns=files, commit_message='Deploy AI Recruit Pro')


if __name__ == '__main__':
    main()
