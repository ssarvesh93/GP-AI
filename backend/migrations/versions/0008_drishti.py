"""words spoken to the assistant, kept apart from the conversation, and a reminder asked for before the consultation is finished"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('encounters', sa.Column('reminder_channel', sa.String(length=12), nullable=True))
    op.add_column('recording_parts', sa.Column('command', app.db.EncryptedText(), nullable=True))


def downgrade():
    op.drop_column('recording_parts', 'command')
    op.drop_column('encounters', 'reminder_channel')
