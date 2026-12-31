"""add recommender files

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-31 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('recommender_files',
    sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('saved_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.Column('data', sa.LargeBinary(), nullable=False),
    sa.Column('model', sa.LargeBinary(), nullable=False),
    sa.CheckConstraint('id = 1', name=op.f('ck_recommender_files_single_row')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_recommender_files'))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('recommender_files')
