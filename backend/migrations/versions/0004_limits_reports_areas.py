"""safety limits, report reading, places and cases without identity"""
from alembic import op
import sqlalchemy as sa
import app.db

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


TABLES = ["safety_limits", "case_records", "case_codes"]
ACTIVE = "current_setting('app.clinic_id', true)"


# Only adds tables and columns, one at a time and without rebuilding a table, so records are never copied or moved.
def upgrade():
    op.create_table('case_records',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('case_key', sa.String(length=64), nullable=False),
    sa.Column('week', sa.Date(), nullable=False),
    sa.Column('age_band', sa.String(length=10), nullable=False),
    sa.Column('sex', sa.String(length=12), nullable=False),
    sa.Column('locality', sa.String(length=80), nullable=False),
    sa.Column('pin_area', sa.String(length=3), nullable=False),
    sa.Column('city', sa.String(length=80), nullable=False),
    sa.Column('district', sa.String(length=80), nullable=False),
    sa.Column('state', sa.String(length=80), nullable=False),
    sa.Column('country', sa.String(length=80), nullable=False),
    sa.Column('place_source', sa.String(length=10), nullable=False),
    sa.Column('code_list', sa.String(length=20), nullable=False),
    sa.Column('clinic_id', sa.String(length=32), nullable=False),
    sa.ForeignKeyConstraint(['clinic_id'], ['clinics.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('case_key')
    )
    with op.batch_alter_table('case_records', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_case_records_clinic_id'), ['clinic_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_case_records_country'), ['country'], unique=False)
        batch_op.create_index(batch_op.f('ix_case_records_district'), ['district'], unique=False)
        batch_op.create_index(batch_op.f('ix_case_records_state'), ['state'], unique=False)
        batch_op.create_index(batch_op.f('ix_case_records_week'), ['week'], unique=False)

    op.create_table('safety_limits',
    sa.Column('key', sa.String(length=40), nullable=False),
    sa.Column('value', sa.Float(), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('set_by', sa.String(length=32), nullable=False),
    sa.Column('replaced_at', app.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('replaced_by', sa.String(length=32), nullable=True),
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('created_at', app.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('clinic_id', sa.String(length=32), nullable=False),
    sa.ForeignKeyConstraint(['clinic_id'], ['clinics.id'], ),
    sa.ForeignKeyConstraint(['replaced_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['set_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('safety_limits', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_safety_limits_clinic_id'), ['clinic_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_safety_limits_key'), ['key'], unique=False)

    op.create_table('case_codes',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('case_id', sa.String(length=32), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('code', sa.String(length=60), nullable=False),
    sa.Column('certainty', sa.String(length=10), nullable=False),
    sa.Column('clinic_id', sa.String(length=32), nullable=False),
    sa.ForeignKeyConstraint(['case_id'], ['case_records.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['clinic_id'], ['clinics.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('case_id', 'kind', 'code')
    )
    with op.batch_alter_table('case_codes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_case_codes_case_id'), ['case_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_case_codes_clinic_id'), ['clinic_id'], unique=False)
        batch_op.create_index('ix_case_codes_kind_code', ['kind', 'code'], unique=False)

    op.add_column('clinics', sa.Column('city', sa.String(length=80), server_default='', nullable=False))
    op.add_column('clinics', sa.Column('district', sa.String(length=80), server_default='', nullable=False))
    op.add_column('clinics', sa.Column('state', sa.String(length=80), server_default='', nullable=False))
    op.add_column('clinics', sa.Column('country', sa.String(length=80), server_default='India', nullable=False))

    op.add_column('documents', sa.Column('analysis', app.db.JSONText(), nullable=True))
    op.add_column('documents', sa.Column('analysis_status', sa.String(length=12), server_default='none', nullable=False))
    op.add_column('documents', sa.Column('analysis_error', sa.String(length=300), server_default='', nullable=False))
    op.add_column('documents', sa.Column('analysis_reviewed_by', sa.String(length=32), nullable=True))
    op.add_column('documents', sa.Column('analysis_reviewed_at', app.db.UTCDateTime(timezone=True), nullable=True))

    op.add_column('observations', sa.Column('heard', app.db.EncryptedText(), nullable=True))

    op.add_column('patients', sa.Column('locality', app.db.EncryptedText(), nullable=True))
    op.add_column('patients', sa.Column('pin_code', app.db.EncryptedText(), nullable=True))
    op.add_column('patients', sa.Column('city', sa.String(length=80), server_default='', nullable=False))
    op.add_column('patients', sa.Column('district', sa.String(length=80), server_default='', nullable=False))
    op.add_column('patients', sa.Column('state', sa.String(length=80), server_default='', nullable=False))
    op.add_column('patients', sa.Column('country', sa.String(length=80), server_default='', nullable=False))


    if op.get_bind().dialect.name == "postgresql":
        for t in TABLES:
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY clinic_isolation ON {t} USING (clinic_id = {ACTIVE}) WITH CHECK (clinic_id = {ACTIVE})")


def downgrade():
    op.drop_column('patients', 'country')
    op.drop_column('patients', 'state')
    op.drop_column('patients', 'district')
    op.drop_column('patients', 'city')
    op.drop_column('patients', 'pin_code')
    op.drop_column('patients', 'locality')

    op.drop_column('observations', 'heard')

    op.drop_column('documents', 'analysis_reviewed_at')
    op.drop_column('documents', 'analysis_reviewed_by')
    op.drop_column('documents', 'analysis_error')
    op.drop_column('documents', 'analysis_status')
    op.drop_column('documents', 'analysis')

    op.drop_column('clinics', 'country')
    op.drop_column('clinics', 'state')
    op.drop_column('clinics', 'district')
    op.drop_column('clinics', 'city')

    with op.batch_alter_table('case_codes', schema=None) as batch_op:
        batch_op.drop_index('ix_case_codes_kind_code')
        batch_op.drop_index(batch_op.f('ix_case_codes_clinic_id'))
        batch_op.drop_index(batch_op.f('ix_case_codes_case_id'))

    op.drop_table('case_codes')
    with op.batch_alter_table('safety_limits', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_safety_limits_key'))
        batch_op.drop_index(batch_op.f('ix_safety_limits_clinic_id'))

    op.drop_table('safety_limits')
    with op.batch_alter_table('case_records', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_case_records_week'))
        batch_op.drop_index(batch_op.f('ix_case_records_state'))
        batch_op.drop_index(batch_op.f('ix_case_records_district'))
        batch_op.drop_index(batch_op.f('ix_case_records_country'))
        batch_op.drop_index(batch_op.f('ix_case_records_clinic_id'))

    op.drop_table('case_records')
