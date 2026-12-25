import unittest

import test_pipeline
from app.extensions import db
from app.models import Membership, User, Application
from app.services.access import REQUIRED


class AccessTests(unittest.TestCase):
    setUp = test_pipeline.PipelineTests.setUp
    login = test_pipeline.PipelineTests.login

    def invite(self, role='Viewer'):
        with self.app.app_context():
            db.session.get(User, 2).is_verified = True
            db.session.get(Application, 1).next_action = 'Private action'
            db.session.commit()
        return self.client.post('/owner/team', data=dict(action='invite', role=role, email='u2@example.com'))

    def join(self, role='Viewer'):
        self.invite(role)
        self.login(2)
        self.client.post('/owner/team', data=dict(action='switch', target=1))

    def test_endpoint_coverage(self):
        self.assertEqual(set(REQUIRED), {r.endpoint for r in self.app.url_map.iter_rules()
                         if r.endpoint.startswith(('owner.', 'chatbot.'))})

    def test_read_only(self):
        self.join()
        for url in ['/owner/jobs/new','/owner/jobs/1/edit','/owner/resume/1','/chat/']:
            self.assertEqual(self.client.get(url).status_code,403,url)
        for url in ['/owner/jobs/1/toggle','/owner/jobs/1/delete','/owner/pipeline/1',
                    '/owner/candidates/1/activity','/chat/query','/chat/reindex']:
            self.assertEqual(self.client.post(url).status_code,403,url)
        for url in ['/owner/dashboard','/owner/team','/owner/jobs','/owner/pipeline',
                    '/owner/candidates/1','/owner/pipeline/report.csv']:
            page=self.client.get(url)
            self.assertEqual(page.status_code,200,url)
            for hidden in [b'/owner/jobs/new',b'/owner/resume/',b'Confidential',
                           b'Private action',b'draggable="true"',b'/chat/']:
                self.assertNotIn(hidden,page.data,url)

    def test_admin_only_and_live_changes(self):
        self.assertEqual(self.invite('Admin').status_code,400)
        self.join('Recruiter')
        admin=self.app.test_client()
        with admin.session_transaction() as session:
            session['_user_id']='1'
        for action in ['role','remove','name','billing','invite']:
            self.assertEqual(self.client.post('/owner/team',data=dict(action=action,target=2,role='Admin')).status_code,403)
        self.assertEqual(self.client.get('/owner/jobs/new').status_code,200)
        self.assertEqual(self.client.post('/owner/jobs/1/delete').status_code,403)
        path='/owner/candidates/1/activity'
        self.client.post(path,data=dict(action='Offer',details='Terms'))
        self.assertEqual(self.client.post(path,data=dict(action='publish',id=1)).status_code,403)
        for role, status in [('Admin',400),('Hiring Manager',302)]:
            self.assertEqual(admin.post('/owner/team',data=dict(action='role',role=role,target=2)).status_code,status)
        self.assertEqual(self.client.get('/owner/jobs/new').status_code,403)
        self.assertEqual(self.client.post(path,data=dict(action='publish',id=1)).status_code,302)
        admin.post('/owner/team',data=dict(action='role',role='Recruiter',target=2))
        self.assertEqual(self.client.post('/owner/pipeline/1',data=dict(status='Rejected',revision=1)).status_code,403)
        admin.post('/owner/team',data=dict(action='role',role='Viewer',target=2))
        self.assertEqual(self.client.get('/chat/').status_code,403)

    def test_bad_membership_fails_closed(self):
        self.join()
        with self.app.app_context():
            db.session.get(Membership,(1,2)).role='Admin'
            db.session.commit()
        self.assertEqual(self.client.get('/owner/team').status_code,403)

    def test_pending_seat_and_duplicate_invite(self):
        self.invite()
        self.invite('Recruiter')
        with self.app.app_context():
            self.assertEqual(db.session.get(Membership, (1,2)).role, 'Viewer')
        self.login(2)
        with self.client.session_transaction() as session:
            session['workspace'] = 1
        self.assertEqual(self.client.get('/owner/pipeline').status_code, 403)

    def test_manager_is_scoped(self):
        self.join('Hiring Manager')
        self.assertEqual(self.client.get('/owner/candidates/2').status_code, 403)
        self.assertEqual(self.client.post('/owner/pipeline/2',
            data={'status':'Reviewed','revision':1}).status_code, 403)
        self.assertEqual(self.client.post('/chat/reindex').status_code, 403)
        self.assertEqual(self.client.get('/owner/candidates/1').status_code, 200)

    def test_dashboard_priorities(self):
        from app.models.application import HiringActivity
        from datetime import datetime, timezone
        with self.app.app_context():
            for i in (1,2):
                db.session.add(HiringActivity(application_id=i,actor=i,kind='Offer',state='Draft',details='Private terms'))
            db.session.get(Application,1).follow_up=datetime.now(timezone.utc).date()
            db.session.commit()
        admin = self.client.get('/owner/dashboard').text
        self.assertIn('Offers awaiting approval',admin)
        self.assertNotIn('Profile2',admin)
        self.assertNotIn('Private terms',admin)
        self.join('Recruiter')
        page=self.client.get('/owner/dashboard').text
        self.assertIn('Follow-ups due',page)
        self.assertNotIn('Offers awaiting approval',page)
        with self.app.app_context():
            db.session.get(Membership,(1,2)).role='Viewer'
            db.session.commit()
        viewer=self.client.get('/owner/dashboard').text
        self.assertNotIn('Follow-ups due',viewer)
        self.assertNotIn('Offers awaiting approval',viewer)
        self.login(3)
        self.assertNotIn('Review your offer',self.client.get('/candidate/dashboard').text)
        with self.app.app_context():
            HiringActivity.query.filter_by(application_id=1).one().state='Published'
            db.session.commit()
        self.assertIn('Review your offer',self.client.get('/candidate/dashboard').text)
        detail=self.client.get('/candidate/applications?application=1').text
        self.assertIn('Private terms',detail)
        self.assertNotIn('South',detail)
