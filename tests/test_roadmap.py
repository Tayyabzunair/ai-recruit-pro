import io
from unittest.mock import patch, MagicMock
from cryptography.fernet import Fernet
import test_pipeline
from app.extensions import db
from app.models import Application
from app.worker import process_one, enqueue


import unittest


class Roadmap(unittest.TestCase):
    setUp = test_pipeline.PipelineTests.setUp
    login = test_pipeline.PipelineTests.login

    def test_async_documents(self):
        self.app.config.update(WORKER_ENABLED=True, DATA_KEY=Fernet.generate_key(), RESUME_BUCKET='mock')
        self.login(3)
        with self.app.app_context():
            db.session.delete(db.session.get(Application, 1))
            db.session.commit()
        r = self.client.post('/candidate/apply/1', data={'resume':(io.BytesIO(b'pdf'),'r.pdf')})
        self.assertIn('/draft/', r.location)
        self.assertIn(b'Preparing', self.client.get(r.location).data)
        with self.app.app_context(), patch('app.services.documents.filter_upload',return_value=('text',b'clean')):
            self.assertTrue(process_one())
        self.assertIn(b'draft_token', self.client.get(r.location).data)
        self.login(1)
        self.assertEqual(self.client.get(r.location).status_code,403)
        with self.app.app_context(), patch('app.services.documents.storage') as s:
            row = db.session.get(Application,2)
            row.object_key, row.pdf = 'resumes/mock', b'clean'
            store = s.return_value
            store.get_object.side_effect = lambda **kw: {'Body':io.BytesIO(store.put_object.call_args.kwargs['Body'])}
            enqueue('archive',application_id=2,key=row.object_key)
            db.session.commit()
            self.assertTrue(process_one())
            self.assertIsNone(row.pdf)
            self.assertNotEqual(store.put_object.call_args.kwargs['Body'],b'clean')

    def test_team(self):
        from app.models import User
        with self.app.app_context():
            db.session.get(User,2).is_verified=True
            db.session.commit()
        self.client.post('/owner/team',data=dict(action='invite',role='Viewer',email='u2@example.com'))
        self.login(2)
        self.assertIn(b'Accept invitation',self.client.get('/owner/team').data)
        self.client.post('/owner/team',data=dict(action='switch',target=1))
        page=self.client.get('/owner/pipeline')
        self.assertIn(b'Profile1',page.data)
        self.assertNotIn(b'Profile2',page.data)
        self.assertEqual(self.client.post('/owner/pipeline/1').status_code,403)
        with self.app.app_context():
            from app.models import Membership
            Membership.query.delete()
            db.session.commit()
        self.assertEqual(self.client.get('/owner/pipeline').status_code,403)

    def test_hybrid(self):
        from app.services.vector_store import VectorStore
        self.app.config['SEMANTIC_SEARCH']=True
        with self.app.app_context(), patch('app.services.vector_store.EmbeddingService.encode',return_value=[1,0]):
            db.session.get(Application,1).embedding=[0,1]
            db.session.get(Application,2).embedding=[1,0]
            db.session.commit()
            hits=VectorStore.search('Python',1)
            self.assertEqual([r['metadata']['application_id'] for r in hits],[1])
            self.assertAlmostEqual(hits[0]['similarity'],0.4)

    def test_hiring(self):
        path='/owner/candidates/1/activity'
        self.client.post(path,data=dict(action='Interview',details='Meeting',starts='2099-05-01T13:00'))
        self.assertIn(b'Meeting',self.client.get('/owner/candidates/1').data)
        self.assertIn(b'Profile1',self.client.get('/owner/insights').data)
        self.client.post(path,data=dict(action='Offer',details='Private terms'))
        self.login(3)
        self.assertIn(b'DTSTART:20990501T130000Z',self.client.get('/candidate/interviews/1.ics').data)
        self.assertNotIn(b'Private terms',self.client.get('/candidate/applications').data)
        self.login(1)
        self.client.post(path,data=dict(action='publish',id=2))
        self.login(3)
        self.assertIn(b'Private terms',self.client.get('/candidate/applications').data)
        self.assertEqual(self.client.post('/candidate/offers/2',data=dict(choice='Accepted')).status_code,302)
        self.assertEqual(self.client.post('/candidate/offers/2',data=dict(choice='Declined')).status_code,404)

    def test_metrics(self):
        self.app.config['MONITOR_TOKEN']='test'
        self.assertEqual(self.client.get('/ops/metrics').status_code,404)
        self.client.get('/owner/dashboard')
        data=self.client.get('/ops/metrics',headers={'Authorization':'Bearer test'}).json
        self.assertGreaterEqual(data['process_requests'],1)
        self.assertIsNotNone(data['process_p95_ms'])

    def test_billing(self):
        from app.services import billing
        self.app.config.update(RELEASE=True,FREE_JOB_LIMIT=1,STRIPE_SECRET_KEY='fake',
                               STRIPE_PRICE_ID='price',PUBLIC_ORIGIN='https://example.com')
        with self.app.app_context(),patch.object(billing,'stripe') as api:
            self.assertFalse(billing.allow_opening(1))
            api.side_effect=[{'id':'cus'}, {'data':[]}, {'url':'https://checkout.stripe.com/example'},
                             {'data':[{'status':'active'}]}, {'data':[{'status':'canceled'}]}]
            self.assertIn('checkout.stripe.com', billing.checkout(1))
            self.assertTrue(billing.allow_opening(1))
            self.assertFalse(billing.allow_opening(1))
            self.assertFalse(billing.allow_opening(2))

    def test_integrations(self):
        import json
        from app.services.integrations import deliver
        self.app.config['WORKSPACE_INTEGRATIONS']=json.dumps({'1':dict(
            token='x'*32,secret='y'*32,url='https://example.com/events')})
        headers={'Authorization':'Bearer '+'x'*32}
        path='/api/v1/workspaces/{}/pipeline'
        self.assertEqual(self.client.get(path.format(2),headers=headers).status_code,404)
        rows=self.client.get(path.format(1),headers=headers).json['counts']
        self.assertEqual(rows,[dict(job_id=1,stage='Pending',count=1)])
        with self.app.app_context(), patch('app.services.integrations.requests.post') as post:
            post.return_value.status_code=204
            deliver('abc',dict(workspace=1))
            self.assertIn('X-Recruit-Signature',post.call_args.kwargs['headers'])

    def test_private_scorecard(self):
        from datetime import datetime
        from app.models.application import HiringActivity
        with self.app.app_context():
            db.session.add(HiringActivity(application_id=1,actor=1,kind='Interview',state='Scheduled',
                                          starts=datetime(2020,1,1),details='Intro'))
            db.session.commit()
        form={'id':1,'action':'score','Skills':4,'Communication':4,'Problem solving':5,'details':'Private feedback'}
        self.assertEqual(self.client.post('/owner/candidates/1/activity',data=form).status_code,302)
        self.assertIn(b'Private feedback',self.client.get('/owner/candidates/1').data)
        self.login(3)
        self.assertNotIn(b'Private feedback',self.client.get('/candidate/applications').data)
