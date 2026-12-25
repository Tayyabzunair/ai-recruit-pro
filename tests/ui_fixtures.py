"""Export synthetic pages for the responsive browser check. Run with the testing configuration only."""
from app import create_app
from app.models import Application,User,Job,Organization,Membership
from app.models.application import ResumeDraft, HiringActivity
from app.extensions import db
from app.demo import seed
from flask import render_template
from pathlib import Path
from datetime import datetime,timedelta
import sys
from loguru import logger
logger.remove()
out=Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
app=create_app('testing')
with app.app_context():
    db.create_all()
    sample=seed()
    for u in User.query.all():
        u.email=u.email.split('+')[0]+'@example.com'
    db.session.add(Organization(id=1,name='Northline Studio'))
    for i,role in enumerate(['Recruiter','Hiring Manager','Viewer'],8):
        db.session.add(User(id=i,name='Morgan Ellis',email=f'hr{i}@example.com',role='Owner',password_hash='none'))
        db.session.add(Membership(organization_id=1,user_id=i,role=role,accepted=True))
    for state in ('queued','failed','ready'):
        db.session.add(ResumeDraft(token=state,user_id=2,job_id=2,state=state,pdf=b'pdf',text='hello',expires_at=datetime.utcnow()+timedelta(minutes=30)))
    db.session.add(HiringActivity(kind='Interview',state='Scheduled',actor=1,application_id=1,starts=datetime.utcnow()+timedelta(days=2),details='Product interview'))
    db.session.add(HiringActivity(kind='Offer',state='Draft',actor=1,application_id=5,details='Example offer for review'))
    db.session.commit()
c=app.test_client()
def save(name,html):
    (out/(name+'.html')).write_text(html)
def capture(name,path):
    r=c.get(path)
    assert r.status_code==200,(name,r.status_code,r.location)
    save(name,r.text)
def login(uid):
    with c.session_transaction() as s:
        s.clear()
        s['_user_id']=str(uid)
        if uid>=8:s['workspace']=1
capture('landing','/')
capture('login','/auth/login')
capture('signup','/auth/signup')
capture('signup-recruiter','/auth/signup?role=Owner')
app.config['DEMO']=True
capture('demo','/')
capture('demologin','/auth/login')
app.config['DEMO']=False
with app.test_request_context('/'):
    for mode in ['security','codes','recover','challenge','reset','verify']:
        save(mode,render_template('auth/security.html',mode=mode,title=mode.capitalize(),codes=['EXAMPLE'],events=[]))
    for code in [403,404,500]:
        save(str(code),render_template(f'errors/{code}.html'))
for uid,role in [(1,'admin'),(8,'recruiter'),(9,'manager'),(10,'viewer')]:
    login(uid)
    for key,p in [('dashboard','dashboard'),('team','team'),('jobs','jobs'),('candidates','candidates'),('profile','candidates/1'),('insights','insights'),('pipeline','pipeline')]:
        capture(role+'-'+key,'/owner/'+p)
    if uid in (1,8):
        capture(role+'-create','/owner/jobs/new')
        capture(role+'-edit','/owner/jobs/1/edit')
    if uid!=10:capture(role+'-chat','/chat/')
login(2)
for name,path in [('dashboard','dashboard'),('jobs','jobs'),('detail','jobs/2'),('apply','apply/2'),('applications','applications'),('review','draft/ready'),('processing','draft/queued'),('failed','draft/failed')]:
    capture('candidate-'+name,'/candidate/'+path)
capture('empty-jobs','/candidate/jobs?q=nonexistentexample')
capture('empty-applications','/candidate/applications?status=Hired')
print('Rendered',len(list(out.glob('*.html'))),'pages and states')