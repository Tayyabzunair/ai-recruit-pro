"""Workspace permissions shared by HTTP handlers and templates."""
from flask import g

# Keys are capabilities. Each row also supplies the label for the Team screen.
PERMISSIONS = {
    'read': 'View jobs, profiles and reports',
    'review': 'Read résumés, private feedback and use the assistant',
    'hire': 'Move candidates, schedule interviews and draft offers',
    'jobs': 'Create, edit and close jobs',
    'approve': 'Publish and withdraw offers',
    'admin': 'Manage members, billing, job deletion and reindexing',
}
ROLES = {
    'Viewer': {'read'},
    'Recruiter': {'read', 'review', 'hire', 'jobs'},
    'Hiring Manager': {'read', 'review', 'hire', 'approve'},
    'Admin': set(PERMISSIONS),
}
ASSIGNABLE = tuple(role for role in ROLES if role != 'Admin')

ENDPOINTS = {
    'read': ('owner.dashboard', 'owner.team', 'owner.jobs', 'owner.pipeline',
             'owner.pipeline_report', 'owner.candidates', 'owner.candidate_detail', 'owner.insights'),
    'review': ('owner.view_resume', 'chatbot.chat_page', 'chatbot.query', 'chatbot.reset'),
    'hire': ('owner.pipeline_update', 'owner.update_status', 'owner.activity'),
    'jobs': ('owner.post_job', 'owner.edit_job', 'owner.toggle_job'),
    'admin': ('owner.delete_job', 'chatbot.reindex'),
}
REQUIRED = {endpoint: key for key, endpoints in ENDPOINTS.items() for endpoint in endpoints}


def can(permission):
    return permission in ROLES.get(g.get('access'), ())
