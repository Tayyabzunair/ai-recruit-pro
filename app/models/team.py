from app.extensions import db


class Organization(db.Model):
    # A founder's existing job portfolio is their initial workspace.
    id = db.Column(db.Integer, db.ForeignKey('users.id'), primary_key=True, autoincrement=False)
    customer = db.Column(db.String(100), unique=True)
    name = db.Column(db.String(100), nullable=False)


class Membership(db.Model):
    organization_id = db.Column(db.Integer, db.ForeignKey('organization.id'), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), primary_key=True)
    role = db.Column(db.String(20), nullable=False)
    accepted = db.Column(db.Boolean, nullable=False, default=False)
    organization = db.relationship(Organization)
    user = db.relationship('User')
