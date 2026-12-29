"""recordings and doctor details"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

TABLES = ["recordings", "recording_parts", "conversation_summaries", "patient_summaries"]
ACTIVE = "current_setting('app.clinic_id', true)"


def upgrade():
    op.create_table('recordings',
    sa.Column('encounter_id', sa.String(length=32), nullable=False),
    sa.Column('patient_id', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('language', sa.String(length=10), nullable=False),
    sa.Column('started_by', sa.String(length=32), nullable=False),
    sa.Column('stopped_at', app.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('deleted_reason', sa.String(length=500), nullable=False),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', app.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('clinic_id', sa.String(length=32), nullable=False),
    sa.ForeignKeyConstraint(['clinic_id'], ['clinics.id'], ),
    sa.ForeignKeyConstraint(['encounter_id'], ['encounters.id'], ),
    sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
    sa.ForeignKeyConstraint(['started_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('recordings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_recordings_clinic_id'), ['clinic_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_recordings_encounter_id'), ['encounter_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_recordings_patient_id'), ['patient_id'], unique=False)

    op.create_table('conversation_summaries',
    sa.Column('encounter_id', sa.String(length=32), nullable=False),
    sa.Column('patient_id', sa.String(length=32), nullable=False),
    sa.Column('interaction_id', sa.String(length=32), nullable=False),
    sa.Column('content', app.db.JSONText(), nullable=False),
    sa.Column('transcript_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('edited', sa.Boolean(), nullable=False),
    sa.Column('reviewed_by', sa.String(length=32), nullable=True),
    sa.Column('reviewed_at', app.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', app.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('clinic_id', sa.String(length=32), nullable=False),
    sa.ForeignKeyConstraint(['clinic_id'], ['clinics.id'], ),
    sa.ForeignKeyConstraint(['encounter_id'], ['encounters.id'], ),
    sa.ForeignKeyConstraint(['interaction_id'], ['ai_interactions.id'], ),
    sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
    sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('conversation_summaries', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_conversation_summaries_clinic_id'), ['clinic_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_conversation_summaries_encounter_id'), ['encounter_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_conversation_summaries_patient_id'), ['patient_id'], unique=False)

    op.create_table('patient_summaries',
    sa.Column('patient_id', sa.String(length=32), nullable=False),
    sa.Column('interaction_id', sa.String(length=32), nullable=False),
    sa.Column('content', app.db.JSONText(), nullable=False),
    sa.Column('record_hash', sa.String(length=64), nullable=False),
    sa.Column('reviewed_by', sa.String(length=32), nullable=True),
    sa.Column('reviewed_at', app.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', app.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('clinic_id', sa.String(length=32), nullable=False),
    sa.ForeignKeyConstraint(['clinic_id'], ['clinics.id'], ),
    sa.ForeignKeyConstraint(['interaction_id'], ['ai_interactions.id'], ),
    sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
    sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('patient_summaries', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_patient_summaries_clinic_id'), ['clinic_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_patient_summaries_patient_id'), ['patient_id'], unique=False)

    op.create_table('recording_parts',
    sa.Column('recording_id', sa.String(length=32), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('storage_key', sa.String(length=80), nullable=True),
    sa.Column('checksum', sa.String(length=64), nullable=False),
    sa.Column('seconds', sa.Float(), nullable=False),
    sa.Column('text', app.db.EncryptedText(), nullable=True),
    sa.Column('language', sa.String(length=10), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('error', sa.String(length=300), nullable=False),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', app.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('clinic_id', sa.String(length=32), nullable=False),
    sa.ForeignKeyConstraint(['clinic_id'], ['clinics.id'], ),
    sa.ForeignKeyConstraint(['recording_id'], ['recordings.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('recording_id', 'seq')
    )
    with op.batch_alter_table('recording_parts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_recording_parts_clinic_id'), ['clinic_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_recording_parts_recording_id'), ['recording_id'], unique=False)

    with op.batch_alter_table('memberships', schema=None) as batch_op:
        batch_op.add_column(sa.Column('council', sa.String(length=120), server_default='', nullable=False))
        batch_op.add_column(sa.Column('qualification', sa.String(length=120), server_default='', nullable=False))
        batch_op.add_column(sa.Column('specialty', sa.String(length=120), server_default='', nullable=False))

    if op.get_bind().dialect.name == "postgresql":
        for t in TABLES:
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY clinic_isolation ON {t} USING (clinic_id = {ACTIVE}) WITH CHECK (clinic_id = {ACTIVE})")


def downgrade():
    with op.batch_alter_table('memberships', schema=None) as batch_op:
        batch_op.drop_column('specialty')
        batch_op.drop_column('qualification')
        batch_op.drop_column('council')

    with op.batch_alter_table('recording_parts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_recording_parts_recording_id'))
        batch_op.drop_index(batch_op.f('ix_recording_parts_clinic_id'))

    op.drop_table('recording_parts')
    with op.batch_alter_table('patient_summaries', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_patient_summaries_patient_id'))
        batch_op.drop_index(batch_op.f('ix_patient_summaries_clinic_id'))

    op.drop_table('patient_summaries')
    with op.batch_alter_table('conversation_summaries', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_conversation_summaries_patient_id'))
        batch_op.drop_index(batch_op.f('ix_conversation_summaries_encounter_id'))
        batch_op.drop_index(batch_op.f('ix_conversation_summaries_clinic_id'))

    op.drop_table('conversation_summaries')
    with op.batch_alter_table('recordings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_recordings_patient_id'))
        batch_op.drop_index(batch_op.f('ix_recordings_encounter_id'))
        batch_op.drop_index(batch_op.f('ix_recordings_clinic_id'))

    op.drop_table('recordings')
