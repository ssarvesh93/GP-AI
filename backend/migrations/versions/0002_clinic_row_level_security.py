"""PostgreSQL row-level security: a second, database-level barrier between clinics.

The application role must not be a superuser, because superusers bypass these policies.
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TABLES = ["patients", "privacy_records", "conditions", "allergies", "medications", "encounters", "encounter_versions",
          "observations", "history_questions", "safety_alerts", "ai_interactions", "suggestions", "knowledge_sources",
          "documents", "lab_results", "medication_orders", "medication_checks", "clinical_notes", "messages", "incidents"]
ACTIVE = "current_setting('app.clinic_id', true)"


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY clinic_isolation ON {t} USING (clinic_id = {ACTIVE}) WITH CHECK (clinic_id = {ACTIVE})")
    # Audit events can be written before a clinic is active (failed sign-in) but only read inside it, and never changed.
    op.execute("ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_events FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY audit_read ON audit_events FOR SELECT USING (chain = {ACTIVE})")
    op.execute("CREATE POLICY audit_write ON audit_events FOR INSERT WITH CHECK (true)")


def downgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    for t in TABLES:
        op.execute(f"DROP POLICY clinic_isolation ON {t}")
        op.execute(f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY audit_read ON audit_events")
    op.execute("DROP POLICY audit_write ON audit_events")
    op.execute("ALTER TABLE audit_events NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_events DISABLE ROW LEVEL SECURITY")
