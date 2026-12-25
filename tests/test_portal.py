import io
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import pymupdf
from app import create_app
from app.extensions import db
from app.models import Application, Job, User
from app.models.application import ResumeDraft
from app.services.vector_store import VectorStore


class Portal(unittest.TestCase):
    def setUp(self):
        self.app = create_app('testing')
        with self.app.app_context():
            db.create_all()
            for i, role in enumerate(['Owner', 'Owner', 'Candidate', 'Candidate'], 1):
                db.session.add(User(id=i, name=f'User {i}', email=f'u{i}@example.com',
                                    password_hash='unused', role=role))
            db.session.add(Job(id=1, posted_by_id=1, title='Engineer',
                               skills='Python', description='Build services'))
            db.session.commit()
        self.client = self.app.test_client()

    def login(self, uid):
        with self.client.session_transaction() as session:
            session.clear()
            session['_user_id'] = str(uid)
            session['_fresh'] = True

    def draft(self):
        self.login(3)
        with pymupdf.open() as doc:
            doc.new_page().insert_text((40, 80), 'Python Engineer with five years of experience building reliable services')
            self.pdf = doc.tobytes()
        response = self.client.post('/candidate/apply/1', data={'resume': (io.BytesIO(self.pdf), 'cv.pdf')})
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            token = ResumeDraft.query.one().token
        self.assertIn(token.encode(), response.data)
        return dict(draft_token=token, job_id=1, full_name='Sample', skills='Python',
                    experience_years='5', email='sample@example.com', phone='123',
                    raw_text='untrusted', filename='wrong.pdf')

    def test_pages(self):
        for page in ['/', '/auth/login', '/auth/signup']:
            self.assertEqual(self.client.get(page).status_code, 200, page)
        for uid, pages in [(1, ['/owner/dashboard','/owner/jobs','/owner/jobs/new',
                                '/owner/jobs/1/edit','/owner/candidates','/chat/']),
                           (3, ['/candidate/dashboard','/candidate/jobs','/candidate/jobs/1',
                                '/candidate/apply/1','/candidate/applications'])]:
            self.login(uid)
            for page in pages:
                with self.subTest(page=page):
                    self.assertEqual(self.client.get(page).status_code, 200)

    def test_private_lifecycle(self):
        data = self.draft()
        path = '/candidate/apply/finalize'
        self.login(4)
        self.assertEqual(self.client.post(path, data=data).status_code, 400)
        self.login(3)
        self.assertEqual(self.client.post(path, data=data).status_code, 302)
        self.assertEqual(self.client.post(path, data=data).status_code, 302)
        with self.app.app_context():
            row = Application.query.one()
            self.assertNotIn('untrusted', row.resume_text)
            self.assertEqual(ResumeDraft.query.count(), 0)
            self.assertEqual(len(VectorStore.search('Python', 1)), 1)
            self.assertEqual(VectorStore.search('Python', 2), [])
        self.login(2)
        self.assertEqual(self.client.get('/owner/resume/1').status_code, 403)
        self.assertEqual(self.client.get('/owner/candidates/1').status_code, 403)
        self.login(1)
        self.assertEqual(self.client.get('/owner/resume/1').data, self.pdf)
        self.assertEqual(self.client.get('/owner/candidates/1').status_code, 200)
        self.assertEqual(self.client.get('/static/uploads/resume.pdf').status_code, 404)
        self.login(3)
        self.assertEqual(self.client.post('/candidate/applications/1/withdraw').status_code, 302)
        with self.app.app_context():
            self.assertEqual(VectorStore.search('Python', 1), [])

    def test_expiry_and_validation(self):
        data = self.draft()
        path = '/candidate/apply/finalize'
        self.assertEqual(self.client.post(path, data=dict(data, experience_years='nan')).status_code, 400)
        with self.app.app_context():
            db.session.get(Job, 1).is_active = False
            db.session.commit()
        self.assertEqual(self.client.post(path, data=data).status_code, 409)
        with self.app.app_context():
            db.session.get(Job, 1).is_active = True
            ResumeDraft.query.one().expires_at = datetime.utcnow() - timedelta(hours=1)
            db.session.commit()
        self.assertEqual(self.client.post(path, data=data).status_code, 400)
        self.assertEqual(self.app.test_cli_runner().invoke(args=['purge-drafts']).exit_code, 0)
        with self.app.app_context():
            self.assertEqual(ResumeDraft.query.count(), 0)

    def test_invalid_pdf(self):
        self.login(3)
        self.client.post('/candidate/apply/1', data={'resume': (io.BytesIO(b'bad'), 'cv.pdf')})
        with self.app.app_context():
            self.assertEqual(ResumeDraft.query.count(), 0)

    def test_csrf_and_health(self):
        self.login(1)
        self.app.config['WTF_CSRF_ENABLED'] = True
        for path in ['/chat/query','/chat/reset','/chat/reindex','/auth/logout']:
            self.assertEqual(self.client.post(path).status_code, 400)
        self.assertEqual(self.client.get('/auth/logout').status_code, 405)
        self.assertEqual(self.client.get('/readyz').status_code, 200)
        with self.app.app_context():
            db.drop_all()
        self.assertEqual(self.client.get('/healthz').status_code, 200)
        self.assertEqual(self.client.get('/readyz').status_code, 503)

    @patch('app.services.vector_store.EmbeddingService.encode', return_value=[3., 4.])
    def test_semantic_search(self, encode):
        self.app.config['SEMANTIC_SEARCH'] = True
        self.client.post('/candidate/apply/finalize', data=self.draft())
        with self.app.app_context():
            self.assertAlmostEqual(VectorStore.search('developer', 1)[0]['similarity'], 1)
            self.assertEqual(VectorStore.search('developer', 2), [])

    def test_signup_login_logout(self):
        data = dict(name='Test Recruiter', email='new@example.com', role='Owner',
                    password='example123', confirm_password='example123')
        self.assertEqual(self.client.post('/auth/signup', data=data).status_code, 302)
        response = self.client.post('/auth/login?next=https://example.org', data=data)
        self.assertEqual(response.location, '/owner/dashboard')
        self.assertEqual(self.client.get('/candidate/jobs').status_code, 403)
        self.client.post('/auth/logout')
        self.assertEqual(self.client.get('/owner/dashboard').status_code, 302)

    def test_status_workflow(self):
        self.client.post('/candidate/apply/finalize', data=self.draft())
        self.assertIn(b'Withdraw', self.client.get('/candidate/applications').data)
        self.login(2)
        path = '/owner/candidates/1/status'
        self.assertEqual(self.client.post(path, data={'status':'Interview','revision':1}).status_code, 403)
        self.login(1)
        self.client.post(path, data={'status':'Interview','revision':1})
        self.login(3)
        self.client.post('/candidate/applications/1/withdraw')
        page = self.client.get('/candidate/applications?status=Interview')
        self.assertIn(b'Engineer', page.data)
        self.assertNotIn(b'Withdraw', page.data)

    def test_production_config(self):
        from app.config import ProductionConfig
        with patch.object(ProductionConfig, 'SECRET_KEY', 'short'):
            with self.assertRaises(RuntimeError):
                create_app('production')
        with patch.object(ProductionConfig, 'SECRET_KEY', 'x'*64), patch.object(
                ProductionConfig, 'SQLALCHEMY_DATABASE_URI', 'sqlite://'):
            with self.assertRaises(RuntimeError):
                create_app('production')

    def test_offline_assistant(self):
        self.client.post('/candidate/apply/finalize', data=self.draft())
        self.login(1)
        for message, expected in [('stats', 'Total Applications: 1'),
                                  ('list jobs', 'Engineer'), ('Python', 'Sample')]:
            reply = self.client.post('/chat/query', json={'message':message})
            self.assertIn(expected, reply.json['reply'])
        self.login(2)
        self.assertEqual(self.client.post('/chat/query', json={'message':'Python'}).json['sources'], [])

    def test_job_posting_and_closure(self):
        self.login(1)
        form = dict(title='Analyst', company='Test', location='Dubai', job_type='Full-time',
                    experience_level='Mid', salary_currency='USD', skills='SQL',
                    description='Analyze synthetic data and prepare reports.')
        self.assertEqual(self.client.post('/owner/jobs/new', data=form).status_code, 302)
        self.login(3)
        self.assertIn(b'Analyst', self.client.get('/candidate/jobs?q=SQL').data)
        self.login(1)
        self.client.post('/owner/jobs/2/toggle')
        self.login(3)
        self.assertNotIn(b'Analyst', self.client.get('/candidate/jobs?q=SQL').data)
        self.assertEqual(self.client.get('/candidate/apply/2').status_code, 302)

    def test_demo_isolation_and_search(self):
        self.assertEqual(self.client.post('/demo/recruiter').status_code, 404)
        from app.demo import enter_demo
        demo = create_app('testing')
        demo.add_url_rule('/demo/<role>', view_func=enter_demo, methods=['POST'])
        with demo.app_context():
            db.create_all()
        client = demo.test_client()
        page = client.post('/demo/recruiter', follow_redirects=True)
        self.assertIn(b'Hiring overview', page.data)
        page = client.get('/owner/candidates?q=Noor')
        self.assertIn(b'Noor Rahman', page.data)
        self.assertNotIn(b'Avery Morgan', page.data)
        client.post('/auth/logout')
        self.assertIn(b'My overview', client.post('/demo/candidate', follow_redirects=True).data)
        with demo.app_context():
            self.assertEqual(Job.query.count(), 4)

    def test_local_assets(self):
        for name in ['portal.css', 'icons.js', 'chat.js', 'upload.js', 'inter.woff2', 'mark.svg', 'portal.js']:
            with self.client.get('/assets/' + name) as asset:
                self.assertEqual(asset.status_code, 200)
        self.assertEqual(self.client.get('/assets/uploads/cv.pdf').status_code, 404)
