"""add_import_content_and_indexed

Revision ID: 317064c5f7d6
Revises: 4cbe1ef1d93f
Create Date: 2026-12-13 02:15:58.612780

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '317064c5f7d6'
down_revision: Union[str, None] = '4cbe1ef1d93f'
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('imports', sa.Column('content', sa.Text(), nullable=True))
    op.add_column('imports', sa.Column('graph_indexed', sa.Boolean(), nullable=True, server_default=sa.text('0')))


def downgrade() -> None:
    op.drop_column('imports', 'graph_indexed')
    op.drop_column('imports', 'content')