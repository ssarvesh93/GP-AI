"""the voice each doctor chose for patient questions"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('memberships', sa.Column('voice', app.db.JSONText(), nullable=True))


def downgrade():
    op.drop_column('memberships', 'voice')
