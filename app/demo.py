"""Disposable example workspaces. Registered only in explicit demo mode."""
from datetime import datetime, timedelta
from secrets import token_hex

import pymupdf
from flask import redirect, session, url_for
from flask_login import current_user, login_user

from app.extensions import db
from app.models import User, Application, Job
from app.services.matcher import SkillMatcher


def sample_pdf(name, title, skills):
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((54, 60), 'AI RECRUIT PRO    /    SYNTHETIC PROFILE', fontsize=11)
        page.insert_text((54, 122), name, fontsize=26)
        page.insert_text((54, 160), title, fontsize=16)
        page.insert_text((54, 210), skills, fontsize=12)
        page.insert_text((54, 262), 'Example only. This profile is fictional.', fontsize=11)
        return document.tobytes()


def seed():
    suffix = token_hex(12)

    def account(name, role):
        email = name.lower().replace(' ', '.') + '+' + suffix + '@example.com'
        user = User(name=name, role=role, email=email)
        user.set_password(token_hex(24))
        db.session.add(user)
        return user

    owner = account('Jordan Ellis', 'Owner')
    applicants = [account(name, 'Candidate') for name in (
        'Avery Morgan', 'Noor Rahman', 'Sam Lee', 'Reese Chen', 'Alex Diaz', 'Morgan Taylor')]
    db.session.flush()
    roles = [
        ('Product Designer', 'Figma, Research, Prototyping, Design systems', 'Remote'),
        ('Backend Engineer', 'Python, SQL, Docker, Flask', 'Dubai'),
        ('Data Analyst', 'Python, SQL, Tableau, Excel', 'London'),
        ('Product Manager', 'Research, Analytics, Strategy', 'Remote')]
    jobs = []
    for title, skills, location in roles:
        job = Job(title=title, posted_by_id=owner.id, company='Northline Studio',
                  location=location, job_type='Full-time', experience_level='Mid',
                  description=f'Join our product team as a {title}. Work with design and engineering to improve customer onboarding.',
                  skills=skills, requirements=skills, deadline=datetime.utcnow().date() + timedelta(days=21))
        db.session.add(job)
        jobs.append(job)
    db.session.flush()
    history = [(0, 0, 'Interview', 0), (1, 2, 'Pending', 0), (2, 1, 'Reviewed', 1),
               (3, 0, 'Pending', 1), (4, 1, 'Shortlisted', 1), (5, 2, 'Hired', 2),
               (0, 3, 'Pending', 3), (2, 2, 'Interview', 3), (1, 0, 'Rejected', 4),
               (4, 2, 'Reviewed', 5), (5, 1, 'Shortlisted', 5), (3, 3, 'Pending', 6)]
    for index, (i, j, status, days) in enumerate(history):
        user, job = applicants[i], jobs[j]
        skills = ', '.join(job.skills_list[:2 + index % 3] + ['Communication'])
        applied = datetime.utcnow() - timedelta(days=days)
        reminder = {0: (1, 'Prepare interview questions'), 3: (0, 'Review portfolio'),
                    4: (2, 'Arrange a screening call'), 11: (-1, 'Review application')}.get(index)
        db.session.add(Application(
            user_id=user.id, job_id=job.id, full_name=user.name,
            email=user.email.split('+')[0] + '@example.com', skills=skills,
            experience_years=i+2, status=status, education='Bachelor of Science',
            applied_at=applied, stage_changed_at=applied,
            follow_up=datetime.utcnow().date() + timedelta(days=reminder[0]) if reminder else None,
            next_action=reminder[1] if reminder else None,
            pdf=sample_pdf(user.name, job.title, skills), resume_filename='sample.pdf',
            resume_text=f'{user.name} {job.title} {skills}',
            skills_required=job.skills, match_score=SkillMatcher.calculate_match(skills, job.skills)))
    db.session.commit()
    return {'recruiter': owner.id, 'candidate': applicants[0].id}


def enter_demo(role):
    if role not in ('recruiter', 'candidate') or current_user.is_authenticated:
        return redirect(url_for('main.index'))
    examples = session.get('demo_examples') or seed()
    session['demo_examples'] = examples
    login_user(db.session.get(User, examples[role]))
    return redirect(url_for('main.index'))
