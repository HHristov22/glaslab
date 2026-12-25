"""Seed Hristo draft

Revision ID: 0add269e6e3e
Revises: 8d4c68c1ac25
Create Date: 2026-12-25 14:46:43.708488

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0add269e6e3e'
down_revision: Union[str, Sequence[str], None] = '8d4c68c1ac25'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("INSERT INTO voices (id,name,language,description,origin) VALUES ('hristo_bg','Христо','bg','','Собствени записи')")


def downgrade() -> None:
    """Downgrade schema."""
    pass
