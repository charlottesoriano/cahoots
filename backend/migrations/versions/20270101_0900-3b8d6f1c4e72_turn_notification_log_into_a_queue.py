"""turn notification_log into a notifications queue

Revision ID: 3b8d6f1c4e72
Revises: 7c1e5a9d2f34
Create Date: 2027-01-01 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel
from sqlalchemy.dialects import postgresql



# revision identifiers, used by Alembic.
revision: str = '3b8d6f1c4e72'
down_revision: Union[str, Sequence[str], None] = '7c1e5a9d2f34'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

status = postgresql.ENUM('pending', 'sent', 'delivered', 'failed', name='notificationstatus', create_type=False)


def upgrade() -> None:
    """Upgrade schema."""
    op.rename_table('notification_log', 'notifications')
    op.execute('ALTER INDEX ix_notification_log_user_id RENAME TO ix_notifications_user_id')
    op.execute('ALTER INDEX ix_notification_log_event_id RENAME TO ix_notifications_event_id')
    op.execute('ALTER TABLE notifications RENAME CONSTRAINT notification_log_pkey TO notifications_pkey')

    # the defaults only fill in rows that already exist. those were logged after
    # sending, so they count as sent and the worker leaves them alone
    status.create(op.get_bind())
    op.add_column('notifications', sa.Column('title', sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default=''))
    op.add_column('notifications', sa.Column('body', sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default=''))
    op.add_column('notifications', sa.Column('data', postgresql.JSONB(), nullable=False, server_default='{}'))
    op.add_column('notifications', sa.Column('status', status, nullable=False, server_default='sent'))
    op.add_column('notifications', sa.Column('attempts', sa.Integer(), nullable=False, server_default='1'))
    for column in ('title', 'body', 'data', 'status', 'attempts'):
        op.alter_column('notifications', column, server_default=None)

    op.add_column('notifications', sa.Column('next_attempt_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('notifications', sa.Column('last_error', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    op.add_column('notifications', sa.Column('push_token', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    op.add_column('notifications', sa.Column('ticket_id', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    op.add_column('notifications', sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    op.execute('UPDATE notifications SET created_at = sent_at')
    op.alter_column('notifications', 'sent_at', nullable=True, server_default=None)
    op.create_index('ix_notifications_due', 'notifications', ['next_attempt_at'], unique=False, postgresql_where=sa.text('next_attempt_at IS NOT NULL'))


def downgrade() -> None:
    """Downgrade schema."""
    # the old table only had notifications that were sent
    op.execute('DELETE FROM notifications WHERE sent_at IS NULL')
    op.drop_index('ix_notifications_due', table_name='notifications')
    op.alter_column('notifications', 'sent_at', nullable=False, server_default=sa.text('now()'))
    for column in ('created_at', 'ticket_id', 'push_token', 'last_error', 'next_attempt_at', 'attempts', 'status', 'data', 'body', 'title'):
        op.drop_column('notifications', column)
    status.drop(op.get_bind())

    op.execute('ALTER TABLE notifications RENAME CONSTRAINT notifications_pkey TO notification_log_pkey')
    op.execute('ALTER INDEX ix_notifications_event_id RENAME TO ix_notification_log_event_id')
    op.execute('ALTER INDEX ix_notifications_user_id RENAME TO ix_notification_log_user_id')
    op.rename_table('notifications', 'notification_log')
