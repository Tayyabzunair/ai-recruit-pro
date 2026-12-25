"""Hosted subscriptions. Read entitlements from the provider on demand."""
import time
import requests
from flask import current_app, abort
from app.models import Job, User, Organization
from app.extensions import db


def enabled():
    cfg = current_app.config
    return bool(cfg['RELEASE'] and cfg['STRIPE_SECRET_KEY'] and cfg['STRIPE_PRICE_ID'])


def stripe(path, params, key=None):
    headers = {'Authorization': 'Bearer ' + current_app.config['STRIPE_SECRET_KEY']}
    if key:
        headers['Idempotency-Key'] = key
    try:
        response = requests.request('POST' if key else 'GET','https://api.stripe.com/v1/'+path,
            headers=headers, timeout=(3,8), allow_redirects=False,
            **({'data':params} if key else {'params':params}))
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError):
        abort(503)


def subscriptions(org):
    if not org or not org.customer:
        return []
    return stripe('subscriptions',dict(customer=org.customer,
        price=current_app.config['STRIPE_PRICE_ID'],status='all'))['data']


def paid(rows):
    return any(row['status'] in ('trialing','active') for row in rows)


def count(uid):
    return Job.query.filter_by(posted_by_id=uid,is_active=True).count()


def allow_opening(uid):
    if not enabled():
        return True
    User.query.filter_by(id=uid).with_for_update().one()
    return count(uid)<current_app.config['FREE_JOB_LIMIT'] or paid(subscriptions(db.session.get(Organization,uid)))


def checkout(uid):
    cfg = current_app.config
    if not enabled():
        abort(404)
    user = User.query.filter_by(id=uid).with_for_update().one()
    org = db.session.get(Organization,uid)
    if not org:
        org = Organization(id=uid,name=user.name[:100])
        db.session.add(org)
    prefix = cfg['PUBLIC_ORIGIN']+'-'+str(uid)
    if not org.customer:
        org.customer = stripe('customers',{'email':user.email},prefix+'-customer')['id']
        db.session.commit()
    back = cfg['PUBLIC_ORIGIN']+'/owner/team'
    rows = subscriptions(org)
    if any(r['status'] not in ('canceled','incomplete_expired') for r in rows):
        return stripe('billing_portal/sessions',dict(customer=org.customer,return_url=back),
                      prefix+'-portal-'+str(int(time.time())//60))['url']
    return stripe('checkout/sessions',{'mode':'subscription','customer':org.customer,
        'success_url':back,'cancel_url':back,'line_items[0][price]':cfg['STRIPE_PRICE_ID'],
        'line_items[0][quantity]':1},prefix+'-checkout-'+str(int(time.time())//86400))['url']
