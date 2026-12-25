from datetime import datetime, timedelta
import unittest
from unittest.mock import patch
from app import create_app
from app.extensions import db
from app.models import User, Application, Job, Audit
from app.models.application import StageChange
from app.services.email_service import EmailService


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app('testing')
        with self.app.app_context():
            db.create_all()
            for i, role in enumerate(['Owner', 'Owner', 'Candidate'], 1):
                db.session.add(User(id=i, name=f'User{i}', role=role,
                                    email=f'u{i}@example.com', password_hash='example'))
            for i, name in enumerate(['North', 'South'], 1):
                db.session.add(Job(id=i, title=name, description='Test', posted_by_id=i))
                db.session.add(Application(id=i, job_id=i, user_id=3,
                    full_name=f'Profile{i}', skills='Python', notes='Confidential',
                    stage_changed_at=datetime.utcnow()-timedelta(days=8)))
            db.session.commit()
        self.client = self.app.test_client()
        self.login(1)

    def login(self, uid):
        with self.client.session_transaction() as s:
            s.clear()
            s['_user_id'] = str(uid)

    def post(self, **changes):
        return self.client.post('/owner/pipeline/1',
            data={'status':'Pending', 'revision':'1', **changes})

    def test_ownership(self):
        page = self.client.get('/owner/pipeline')
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'Profile1', page.data)
        self.assertNotIn(b'Profile2', page.data)
        self.assertNotIn(b'Confidential', page.data)
        self.assertNotIn(b'Profile1', self.client.get('/owner/pipeline?job_id=2').data)
        self.login(2)
        self.assertEqual(self.post(status='Interview').status_code,403)
        self.login(3)
        for path in ['/owner/pipeline','/owner/pipeline/report.csv']:
            self.assertEqual(self.client.get(path).status_code,403)
        self.assertEqual(self.post().status_code,403)

    @patch.object(EmailService, 'send_status_update')
    def test_follow_up_and_history(self, send):
        yesterday = datetime.utcnow().date()-timedelta(days=1)
        result = self.post(next_action='Call hiring team', follow_up=yesterday.isoformat())
        self.assertTrue(result.json['saved'])
        send.assert_not_called()
        self.assertIn(b'Call hiring team', self.client.get('/owner/pipeline?focus=overdue').data)
        self.assertNotIn(b'Profile1', self.client.get('/owner/pipeline?focus=today').data)
        self.assertIn(b'Profile1', self.client.get('/owner/pipeline?focus=waiting').data)
        self.assertEqual(self.post(status='Reviewed').status_code,409)
        self.assertEqual(self.post(status='Interview', revision=2).status_code,200)
        self.assertEqual(self.post(status='Interview', revision=2).status_code,409)
        self.assertNotIn(b'Profile1', self.client.get('/owner/pipeline?focus=waiting').data)
        self.assertEqual(send.call_count,1)
        self.assertIn('Pending → Interview',self.client.get('/owner/candidates/1').text)
        self.login(3)
        page = self.client.get('/candidate/applications')
        self.assertNotIn(b'Call hiring team',page.data)
        self.assertNotIn(b'Confidential',page.data)
        self.assertIn(b'Interview',page.data)
        self.login(1)
        self.assertEqual(self.post(status='Hired',revision=3).status_code,200)
        with self.app.app_context():
            row = db.session.get(Application,1)
            self.assertIsNone(row.follow_up)
            self.assertIsNone(row.next_action)
            self.assertEqual(row.notes,'Confidential')
            self.assertEqual(StageChange.query.count(),2)
            self.assertEqual(Audit.query.filter_by(action='status_Hired').count(),1)
            db.session.delete(row)
            db.session.commit()
            self.assertEqual(StageChange.query.count(),0)

    def test_bad_fields_and_csrf(self):
        for values in [dict(follow_up='2026-02-30'), dict(status='Other'),
                       dict(next_action='x'*181)]:
            self.assertEqual(self.post(**values).status_code,400)
        self.app.config['WTF_CSRF_ENABLED'] = True
        self.assertEqual(self.post(status='Reviewed').status_code,400)
        with self.app.app_context():
            self.assertEqual(db.session.get(Application,1).revision,1)

    def test_summary(self):
        with self.app.app_context():
            db.session.get(Job,1).title = '=SUM(A1)'
            db.session.commit()
        report = self.client.get('/owner/pipeline/report.csv?q=Python')
        self.assertEqual(report.status_code,200)
        self.assertIn("'=SUM(A1)",report.text)
        for value in ['South','Confidential','Profile1']:
            self.assertNotIn(value,report.text)
        self.assertEqual(len(self.client.get('/owner/pipeline/report.csv?focus=today').text.splitlines()),1)

    def test_pagination_and_search(self):
        with self.app.app_context():
            for i in range(4,26):
                db.session.add(Application(user_id=i,job_id=1,full_name='Test User',skills='Java'))
            db.session.commit()
        page=self.client.get('/owner/pipeline?page_Pending=2')
        self.assertEqual(page.status_code,200)
        self.assertEqual(page.text.count('class="appcard"'),3)
        self.assertEqual(self.client.get('/owner/pipeline?q=Python').text.count('class="appcard"'),1)
