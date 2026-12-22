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
