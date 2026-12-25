import io
import json
import re
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from cryptography.fernet import Fernet
import pymupdf
import pyotp

from app import create_app
from app.extensions import db
from app.models import User, Task, Audit, Heartbeat
from app.operations import cipher
from app.services.resume_parser import filter_upload
from app.worker import enqueue, process_one, maintain


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        app = self.app = create_app('testing')
        app.config.update(RELEASE=True, WORKER_ENABLED=True, DATA_KEY=Fernet.generate_key(),
                          RECRUITER_EMAILS={'recruit@example.com'}, PUBLIC_ORIGIN='https://test.example',
                          RESEND_API_KEY='testing', MAIL_DEFAULT_SENDER='hr@example.com',
                          MONITOR_TOKEN='t'*40)
        with app.app_context():
            db.create_all()
        self.client = app.test_client()
        self.login = dict(email='recruit@example.com', password='Testing-User-123')

    def signup(self):
        data = dict(self.login, name='Test', confirm_password=self.login['password'], role='Owner')
        self.assertEqual(self.client.post('/auth/signup', data=data).status_code, 302)
        return self.link()

    def link(self):
        with self.app.app_context():
            task = Task.query.order_by(Task.created.desc()).first()
            self.assertNotIn(b'recruit@example.com', task.payload)
            data = json.loads(cipher().decrypt(task.payload))
            return re.search(r'/auth/account/\S+', data['text'])[0]

    def verify(self):
        link = self.signup()
        self.assertEqual(self.client.post(link, data=self.login).status_code, 302)
        return link

    def test_email_authenticator_and_recovery(self):
        link = self.verify()
        self.assertEqual(self.client.post(link, data=self.login).status_code, 400)
        self.assertEqual(self.client.post('/auth/login', data=self.login).location, '/auth/challenge')
        self.assertIn(b'data:image/svg+xml', self.client.get('/auth/challenge').data)
        with self.client.session_transaction() as session:
            secret = Fernet(self.app.config['DATA_KEY']).decrypt(session['enrollment'].encode()).decode()
        code = pyotp.TOTP(secret).now()
        self.assertEqual(self.client.post('/auth/challenge',data={'code':'bad'}).status_code, 302)
        codes = self.client.post('/auth/challenge',data={'code':code})
        backup = re.findall(rb'<code class="block">(\w+)</code>', codes.data)
        self.assertEqual(len(backup), 8)
        self.assertEqual(self.client.get('/owner/dashboard').status_code, 200)
        self.client.post('/auth/logout')
        self.client.post('/auth/login', data=self.login)
        self.assertEqual(self.client.post('/auth/challenge',data={'code':code}).location, '/auth/challenge')
        self.assertEqual(self.client.post('/auth/challenge',data={'code':backup[0].decode()}).location, '/owner/dashboard')
        self.client.post('/auth/logout')
        self.client.post('/auth/login', data=self.login)
        self.assertEqual(self.client.post('/auth/challenge',data={'code':backup[0].decode()}).location, '/auth/challenge')
        with self.app.app_context():
            self.assertEqual(Audit.query.filter_by(action='recovery_code_used').count(), 1)

    def test_reset_expiry_and_revocation(self):
        self.login['email'] = 'applicant@example.com'
        self.client.post('/auth/signup', data=dict(self.login, role='Candidate', name='Example',
                                                  confirm_password=self.login['password']))
        self.client.post(self.link(), data=self.login)
        self.client.post('/auth/login', data=self.login)
        self.assertEqual(self.client.get('/candidate/dashboard').status_code, 200)
        other = self.app.test_client()
        other.post('/auth/recover', data=self.login)
        link = self.link()
        with patch('time.time', return_value=time.time()+2000):
            self.assertEqual(other.get(link).status_code, 400)
        self.assertEqual(other.post(link, data={'password':'secure-test-1234'}).status_code, 302)
        self.assertEqual(other.post(link, data=self.login).status_code, 400)
        self.assertEqual(self.client.get('/candidate/dashboard').status_code, 302)

    def test_enrollment_policy(self):
        data = dict(self.login, name='Unauthorized', email='other@example.com',
                    confirm_password=self.login['password'], role='Owner')
        self.assertEqual(self.client.post('/auth/signup', data=data).status_code, 403)
        self.signup()
        self.client.post('/auth/login', data=self.login)
        self.assertEqual(self.client.get('/owner/dashboard').status_code, 302)

    def test_quota(self):
        for _ in range(6):
            self.assertEqual(self.client.post('/auth/recover',data=self.login).status_code, 302)
        self.assertEqual(self.client.post('/auth/recover',data=self.login).status_code, 429)

    @patch('app.worker.requests.post')
    def test_retry_and_dead_letter(self, post):
        with self.app.app_context():
            enqueue('email', subject='example')
            db.session.commit()
            post.return_value.status_code = 503
            for _ in range(5):
                Task.query.one().available = datetime.utcnow()
                db.session.commit()
                self.assertTrue(process_one())
            self.assertFalse(process_one())
            task = Task.query.one()
            self.assertIsNone(task.available)
            task.created = datetime.utcnow() - timedelta(days=8)
            db.session.commit()
            maintain()
            self.assertFalse(Task.query.count())

    @patch('app.worker.requests.post')
    def test_delivery_and_monitoring(self, post):
        self.signup()
        post.return_value.status_code = 200
        with self.app.app_context():
            self.assertTrue(process_one())
            self.assertFalse(process_one())
            self.assertEqual(post.call_count, 1)
            self.assertIn('Idempotency-Key', post.call_args.kwargs['headers'])
            db.session.add(Heartbeat(id=1, seen=datetime.utcnow()))
            db.session.commit()
        self.assertEqual(self.client.get('/readyz').status_code, 200)
        self.assertEqual(self.client.get('/ops/metrics').status_code, 404)
        data = self.client.get('/ops/metrics',headers={'Authorization':'Bearer '+'t'*40}).json
        self.assertTrue(data['worker_healthy'])

    def test_filter(self):
        with pymupdf.open() as document:
            document.new_page().insert_text((100,100),'Synthetic PDF for processing')
            text, pdf = filter_upload(document.tobytes())
            self.assertIn('Synthetic',text)
            with pymupdf.open(stream=pdf,filetype='pdf') as result:
                self.assertEqual(len(result),1)
                self.assertFalse(result[0].get_text())
            document.embfile_add('file.txt', b'example')
            with self.assertRaises(ValueError):
                filter_upload(document.tobytes())
        with self.assertRaises(ValueError):
            filter_upload(b'not a pdf')

    def test_https_csrf_flow(self):
        self.app.config.update(WTF_CSRF_ENABLED=True, SESSION_COOKIE_SECURE=True)
        page = self.client.get('/auth/recover', base_url='https://test.example')
        self.assertEqual(page.headers['Referrer-Policy'],'strict-origin')
        self.assertNotIn('unsafe-eval', page.headers['Content-Security-Policy'])
        token = re.search(rb'name="csrf_token" value="([^"]+)"',page.data)[1].decode()
        result = self.client.post('/auth/recover', base_url='https://test.example',
            data={'csrf_token':token, 'email':'nobody@example.com'},
            headers={'Referer':'https://test.example/'})
        self.assertEqual(result.status_code, 302)

    def test_application_outbox(self):
        from app.models import Job, Application
        with self.app.app_context():
            for role in ['Owner', 'Candidate']:
                user = User(name=role, email=role.lower()+'@example.com', role=role,
                            is_verified=True, password_hash='unused')
                db.session.add(user)
            db.session.flush()
            db.session.add(Job(title='Engineer', description='Develop applications',
                               skills='Python', posted_by_id=1))
            db.session.commit()
        with self.client.session_transaction() as session:
            session['_user_id'] = '2:0'
        with pymupdf.open() as doc:
            doc.new_page().insert_text((50,50),'Python Developer')
            pdf = doc.tobytes()
        page = self.client.post('/candidate/apply/1',data={'resume':(io.BytesIO(pdf),'cv.pdf')})
        from app.worker import process_one
        with self.app.app_context():
            self.assertTrue(process_one())
        page = self.client.get(page.location)
        token = re.search(rb'name="draft_token" value="([^"]+)"',page.data)[1].decode()
        result = self.client.post('/candidate/apply/finalize', data=dict(
            job_id=1, draft_token=token, full_name='Sample', skills='Python', email='candidate@example.com'))
        self.assertEqual(result.status_code,302)
        with self.app.app_context():
            self.assertEqual(Task.query.filter_by(kind='email').count(), 2)
            self.assertNotEqual(Application.query.one().pdf, pdf)
            self.assertEqual(Audit.query.filter_by(action='application_submitted').count(), 1)

    def test_skill_coverage(self):
        from app.services.matcher import SkillMatcher
        self.assertEqual(SkillMatcher.calculate_match('JavaScript, JS, Cooking', 'Java, JS'), 50)
        self.assertEqual(SkillMatcher.calculate_match('C++, C#, Ruby', 'C, Java'), 0)
        self.assertEqual(SkillMatcher.calculate_match('SQL, Python', 'SQL, PY'), 100)

    @patch('app.services.rag_service.AIService.generate')
    def test_no_ai_without_consent(self, generate):
        from app.services.rag_service import RAGService
        rows = [dict(document='Private', similarity=1, metadata=dict(
            ai_allowed=False, application_id=1, candidate_name='Test',
            job_title='Test', status='Pending', match_score=42))]
        with patch('app.services.rag_service.VectorStore.search', return_value=rows):
            result = RAGService.answer_query('Python', 1)
        self.assertIn('Test',result['answer'])
        generate.assert_not_called()

    def test_demo_has_separate_database_options(self):
        from app.config import DemoConfig
        self.assertNotIn('connect_args',DemoConfig.SQLALCHEMY_ENGINE_OPTIONS)
        self.assertFalse(DemoConfig.RELEASE)
        self.assertFalse(DemoConfig.WORKER_ENABLED)

    def test_retention_is_preview_first(self):
        from app.models import Application
        with self.app.app_context():
            for i, state in enumerate(['Pending','Rejected','Hired'],1):
                db.session.add(Application(job_id=i, user_id=i, status=state,
                    updated_at=datetime.utcnow()-timedelta(days=80)))
            db.session.commit()
            runner = self.app.test_cli_runner()
            args = ['retire-rejections','--days','60']
            self.assertIn('Preview: 1',runner.invoke(args=args).output)
            self.assertEqual(Application.query.count(),3)
            self.assertEqual(runner.invoke(args=args+['--apply']).exit_code,0)
            self.assertEqual(Application.query.count(),2)
