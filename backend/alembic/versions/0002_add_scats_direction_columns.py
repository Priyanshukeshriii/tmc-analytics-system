"""add scats direction columns

Revision ID: 0002
Revises: 0001
Create Date: 2024-06-23 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add SCATS-style directional columns
    op.add_column('movement_events', sa.Column('speed', sa.Float(), nullable=True))
    op.add_column('movement_events', sa.Column('direction', sa.String(length=50), nullable=True))
    op.add_column('movement_events', sa.Column('entry_direction', sa.String(length=20), nullable=True))
    op.add_column('movement_events', sa.Column('exit_direction', sa.String(length=20), nullable=True))
    op.add_column('movement_events', sa.Column('bound_direction', sa.String(length=20), nullable=True))
    
    # Add index for SCATS-style analytical queries
    op.create_index(
        'ix_movement_events_bound_direction',
        'movement_events',
        ['bound_direction', 'movement'],
        unique=False
    )


def downgrade() -> None:
    op.drop_index('ix_movement_events_bound_direction', table_name='movement_events')
    op.drop_column('movement_events', 'bound_direction')
    op.drop_column('movement_events', 'exit_direction')
    op.drop_column('movement_events', 'entry_direction')
    op.drop_column('movement_events', 'direction')
    op.drop_column('movement_events', 'speed')
