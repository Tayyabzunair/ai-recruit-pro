"""Administrative commands for bounded retention and failed-work recovery."""
import click
from datetime import datetime, timedelta
from app.extensions import db
from app.models import Application
from app.models.application import ApplicationStatus
from app.models.operations import Audit, Task


def register_commands(app):
    @app.cli.command('retire-rejections')
    @click.option('--days', type=click.IntRange(min=1), required=True)
    @click.option('--apply', is_flag=True, help='Delete matching rejected records. Default is preview only.')
    def retire(days, apply):
        """Remove rejected applications after the approved retention period."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        query = Application.query.filter(Application.status == ApplicationStatus.REJECTED,
                                         Application.updated_at < cutoff)
        if not apply:
            click.echo(f'Preview: {query.count()} rejected applications eligible')
            return
        rows = query.order_by(Application.id).limit(100).with_for_update(skip_locked=True).all()
        for row in rows:
            db.session.add(Audit(action='application_retired', target=row.id))
            if row.object_key:
                from app.worker import enqueue
                enqueue('erase', key=row.object_key)
            db.session.delete(row)
        db.session.commit()
        click.echo(f'Retired {len(rows)} records (maximum 100 per run)')

    @app.cli.command('failed-work')
    def failures():
        """Inspect tasks without exposing their payloads."""
        for task in Task.query.filter(Task.available.is_(None)).order_by(Task.created).limit(100):
            click.echo(f'{task.id} {task.kind} {task.created} UTC')

    @app.cli.command('retry-work')
    @click.argument('task_id')
    def retry(task_id):
        """Requeue one failed item after fixing the delivery issue."""
        task = Task.query.filter_by(id=task_id, available=None).with_for_update().first()
        if not task:
            raise click.ClickException('No matching failed task.')
        if task.kind == 'email' and task.created < datetime.utcnow() - timedelta(hours=23):
            raise click.ClickException('Email too old for safe retry.')
        task.attempts = 0
        task.available = datetime.utcnow()
        db.session.add(Audit(action='task_requeued'))
        db.session.commit()
        click.echo('Queued')
