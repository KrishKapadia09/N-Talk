-- Migration: inject JOIN CARDINALITY rule into existing db_prompts rows
-- Purpose: stop the SQL model from using INNER JOIN on optional/sparse
--          relationships (inventory per warehouse+product, invoices per
--          order, payments per invoice, etc), which silently zeroes out
--          the whole result set when even one linked table is incomplete.
-- Safe to re-run: guarded by NOT LIKE so it never double-inserts.
-- Created: 2026-07-20

UPDATE db_prompts
SET prompt_template = REPLACE(
    prompt_template,
    'Generate the SQL query now:',
    '=== JOIN CARDINALITY (INNER vs LEFT) ===
- Before writing a JOIN, ask: "is this relationship guaranteed to exist for
  every row on the left side, right now, for this data?" If not, use LEFT
  JOIN, not INNER JOIN.
- INNER JOIN silently drops the entire row if ANY joined table has no
  matching record. Chaining several INNER JOINs multiplies this risk -
  one sparse or partially-populated table anywhere in the chain can zero
  out the whole result even though every individual table has data.
- Default to LEFT JOIN for: inventory/stock tables, invoices, payments,
  shipping/tracking records, reviews, optional profile fields, and any
  table describing something that may not have happened yet or may not
  apply to every row (e.g. not every order has a payment yet, not every
  product+warehouse pair has a stocked inventory row).
- Only use INNER JOIN when the relationship is structurally guaranteed -
  e.g. order_items to orders (an order_item cannot exist without an
  order), order_items to products (must reference a real product).
- When in doubt, prefer LEFT JOIN. A row with some NULL columns is far
  more useful to the user than a query that silently returns zero rows.

Generate the SQL query now:'
)
WHERE database_type IN ('PostgreSQL', 'MySQL', 'MSSQL', 'SQLite')
  AND prompt_template NOT LIKE '%JOIN CARDINALITY%';