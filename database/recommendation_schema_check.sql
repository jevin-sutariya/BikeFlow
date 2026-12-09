-- Confirm the Recommendation Agent's assumed table columns and constraints.
-- Run in pgAdmin against the BikeFlow database before the first execution.

SELECT
    column_name,
    data_type,
    udt_name,
    is_nullable,
    column_default
FROM information_schema.columns
WHERE table_schema = current_schema()
  AND table_name = 'recommendations'
ORDER BY ordinal_position;

SELECT
    conname AS constraint_name,
    pg_get_constraintdef(oid) AS constraint_definition
FROM pg_constraint
WHERE conrelid = 'recommendations'::regclass
ORDER BY conname;
