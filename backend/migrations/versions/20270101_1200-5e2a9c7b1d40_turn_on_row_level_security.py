"""turn on row level security

Revision ID: 5e2a9c7b1d40
Revises: 3b8d6f1c4e72
Create Date: 2027-01-01 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '5e2a9c7b1d40'
down_revision: Union[str, Sequence[str], None] = '3b8d6f1c4e72'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = [
    'users',
    'events',
    'event_members',
    'event_invites',
    'itinerary_items',
    'itinerary_comments',
    'expenses',
    'expense_shares',
    'polls',
    'poll_options',
    'poll_votes',
    'availability_slots',
    'packing_items',
    'notifications',
    'alembic_version',  # Alembic's own table, public like the others
]


# there are no policies on purpose: that blocks Supabase's public API completely. the
# backend still works because it connects as the tables' owner, which RLS doesn't limit
def upgrade() -> None:
    """Upgrade schema."""
    for table in TABLES:
        op.execute(f'ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    """Downgrade schema."""
    for table in TABLES:
        op.execute(f'ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY')
