"""Local interactive credential entry for a private Space. Never prints values."""
import getpass
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parent
STORE = ROOT.parent.parent / 'work' if ROOT.parent.name == 'outputs' else ROOT.parent / 'work'
FILE = STORE / 'release-secrets.json'


def configure():
    if not sys.stdin.isatty():
        raise SystemExit('Use an interactive terminal.')
    os.umask(0o077)
    FILE.parent.mkdir(mode=0o700, exist_ok=True)
    if FILE.is_symlink() or (FILE.exists() and FILE.stat().st_mode & 0o077):
        raise SystemExit('Only private, non-symlink settings files are supported.')
    settings = json.loads(FILE.read_text()) if FILE.exists() else {}
    for key, label in [
        ('DATABASE_URL', 'PostgreSQL TLS URL (port 443 or 8080, sslmode=verify-full)'),
        ('RESEND_API_KEY', 'Resend sending API key'),
        ('MAIL_DEFAULT_SENDER', 'Verified sender email'),
        ('RECRUITER_EMAILS', 'Approved recruiter addresses, comma-separated'),
        ('GENAI_API_KEY', 'Gemini API key'),
        ('GEMINI_MODEL', 'Gemini model ID available in your account')]:
        value = getpass.getpass(label + ' (blank keeps existing): ').strip()
        if value:
            if key == 'DATABASE_URL':
                uri = urlsplit(value)
                if (uri.scheme not in ('postgresql', 'postgres') or uri.port not in (443, 8080)
                        or parse_qs(uri.query).get('sslmode') != ['verify-full']):
                    raise SystemExit('Check PostgreSQL scheme, port and TLS verification setting.')
            settings[key] = value
    with open(FILE, 'w', opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW, 0o600)) as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(settings, f)
    print(FILE)
    print('Saved locally outside the repository. Configured keys:', ', '.join(settings))


if __name__ == '__main__':
    configure()
