"""add trim mode and kept segments to video_trim_tasks

Revision ID: c7a1f4e29b03
Revises: da411dc8697b
Create Date: 2026-12-26 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7a1f4e29b03'
down_revision: Union[str, None] = 'da411dc8697b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns() -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "video_trim_tasks" not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns("video_trim_tasks")}


def upgrade() -> None:
    # Only alter when the table already exists. On a fresh database the table is
    # created later from the SQLAlchemy metadata (create_all), which already
    # contains both columns; on an existing install alembic adds them here.
    columns = _existing_columns()
    if not columns:
        return
    with op.batch_alter_table('video_trim_tasks', schema=None) as batch_op:
        if 'mode' not in columns:
            batch_op.add_column(
                sa.Column('mode', sa.String(length=16), server_default='keep', nullable=False)
            )
        if 'segments_json' not in columns:
            batch_op.add_column(sa.Column('segments_json', sa.Text(), nullable=True))


def downgrade() -> None:
    columns = _existing_columns()
    if not columns:
        return
    with op.batch_alter_table('video_trim_tasks', schema=None) as batch_op:
        if 'segments_json' in columns:
            batch_op.drop_column('segments_json')
        if 'mode' in columns:
            batch_op.drop_column('mode')
