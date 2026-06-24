"""
check_and_fix_schema.py — Verify and fix the movement_events schema.
"""
import sys
sys.path.insert(0, ".")

from database.database import engine
from sqlalchemy import inspect, text

insp = inspect(engine)
cols = insp.get_columns("movement_events")
print("=== CURRENT COLUMNS ===")
for c in cols:
    print("  {}: {}".format(c["name"], c["type"]))
print()

# Check if SCATS columns exist
col_names = set()
for c in cols:
    col_names.add(c["name"])

missing = []
for needed in ["speed", "direction", "entry_direction", "exit_direction", "bound_direction"]:
    if needed not in col_names:
        missing.append(needed)

if missing:
    print("MISSING COLUMNS: {}".format(missing))
    with engine.begin() as conn:
        for col in missing:
            if col == "speed":
                sql = "ALTER TABLE movement_events ADD COLUMN {} FLOAT".format(col)
            else:
                sql = "ALTER TABLE movement_events ADD COLUMN {} VARCHAR(50)".format(col)
            print("  Adding: {}...".format(col))
            conn.execute(text(sql))
    print("COLUMNS ADDED SUCCESSFULLY!")
else:
    print("ALL COLUMNS PRESENT - schema is correct")

# Check row count
with engine.connect() as conn:
    result = conn.execute(text("SELECT COUNT(*) FROM movement_events"))
    count = result.scalar()
    print("Current row count: {}".format(count))

# Also add the index if it doesn't exist
try:
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_movement_events_bound_direction "
            "ON movement_events (bound_direction, movement)"
        ))
    print("Index ix_movement_events_bound_direction ensured.")
except Exception as e:
    print("Index already exists or error: {}".format(e))

print("Schema check complete!")
