"""add created_by to expenses

Revision ID: 7c1e5a9d2f34
Revises: bf194cafcb06
Create Date: 2026-12-30 07:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel



# revision identifiers, used by Alembic.
revision: str = '7c1e5a9d2f34'
down_revision: Union[str, Sequence[str], None] = 'bf194cafcb06'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # add it as nullable first: existing rows have no value yet
    op.add_column('expenses', sa.Column('created_by', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    # the real creator was never recorded, so the payer is the best guess
    op.execute("UPDATE expenses SET created_by = paid_by")
    op.alter_column('expenses', 'created_by', nullable=False)

    op.create_index(op.f('ix_expenses_created_by'), 'expenses', ['created_by'], unique=False)
    op.create_foreign_key('expenses_created_by_fkey', 'expenses', 'users', ['created_by'], ['id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('expenses_created_by_fkey', 'expenses', type_='foreignkey')
    op.drop_index(op.f('ix_expenses_created_by'), table_name='expenses')
    op.drop_column('expenses', 'created_by')
