"""questions asked until the history is complete"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('encounters', sa.Column('interview', app.db.JSONText(), nullable=True))
    op.add_column('history_questions', sa.Column('topic', sa.String(length=20), nullable=True))


def downgrade():
    op.drop_column('history_questions', 'topic')
    op.drop_column('encounters', 'interview')
