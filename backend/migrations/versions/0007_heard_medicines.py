"""medicines the doctor said, waiting for the doctor to save them, and answers typed in another language"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('encounters', sa.Column('heard_medicines', app.db.JSONText(), nullable=True))
    op.add_column('history_questions', sa.Column('answer_original', app.db.EncryptedText(), nullable=True))


def downgrade():
    op.drop_column('history_questions', 'answer_original')
    op.drop_column('encounters', 'heard_medicines')
