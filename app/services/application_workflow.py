"""Business operations for application workflow changes."""
from datetime import datetime

from sqlalchemy.orm.exc import StaleDataError

from app.extensions import db
from app.models.application import StageChange
from app.operations import audit
from app.services.email_service import EmailService


class ConcurrentApplicationUpdate(Exception):
    """Raised when another recruiter edit wins the optimistic lock."""


def update_application(row, *, stage, follow_up, next_action, notes, actor_id):
    """Apply a validated recruiter edit and commit the workflow transaction.

    Request parsing and ownership checks belong to the HTTP adapter. This
    operation owns the state transition, history, audit event and notification.
    """
    previous = row.status
    changed_stage = previous != stage

    row.next_action = next_action or None
    row.follow_up = follow_up
    row.notes = notes or None
    row.revision += 1
    if changed_stage:
        if stage in ('Hired','Rejected'):
            for item in row.activities:
                if item.state in ('Scheduled','Draft','Published'):
                    item.state = 'Cancelled'
        row.status = stage
        row.stage_changed_at = datetime.utcnow()
        db.session.add(StageChange(
            application_id=row.id,
            actor_id=actor_id,
            previous=previous,
            stage=stage,
            changed_at=row.stage_changed_at,
        ))
        audit('status_' + stage, row.id)
    else:
        audit('follow_up_or_notes_edited', row.id)

    try:
        db.session.flush()
        if changed_stage:
            from app.services.integrations import publish
            publish(row, 'stage.changed')
            EmailService.send_status_update(row, previous, stage)
        db.session.commit()
    except StaleDataError as exc:
        db.session.rollback()
        raise ConcurrentApplicationUpdate from exc

    return changed_stage
