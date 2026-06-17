"""create movement_events table

Revision ID: 0001
Revises: 
Create Date: 2024-06-17 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('movement_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('track_id', sa.Integer(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('movement', sa.String(length=50), nullable=False),
        sa.Column('vehicle_group', sa.String(length=50), nullable=False),
        sa.Column('camera_id', sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('camera_id', 'track_id', name='uq_camera_track')
    )
    op.create_index('ix_movement_events_id', 'movement_events', ['id'], unique=False)
    op.create_index('ix_movement_events_timestamp', 'movement_events', ['timestamp'], unique=False)
    op.create_index('ix_movement_events_camera_timestamp', 'movement_events', ['camera_id', 'timestamp'], unique=False)
    op.create_index('ix_movement_events_group_movement', 'movement_events', ['vehicle_group', 'movement'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_movement_events_group_movement', table_name='movement_events')
    op.drop_index('ix_movement_events_camera_timestamp', table_name='movement_events')
    op.drop_index('ix_movement_events_timestamp', table_name='movement_events')
    op.drop_index('ix_movement_events_id', table_name='movement_events')
    op.drop_table('movement_events')
