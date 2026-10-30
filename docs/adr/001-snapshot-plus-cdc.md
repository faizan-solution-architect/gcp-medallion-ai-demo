# ADR 001: Initial snapshot + CDC for transactions, full snapshot for products

**Decision.** Customers, orders, order lines and reviews arrive as one initial
full snapshot (op = r) followed by change events (op = c/u/d). Products arrive
as a full snapshot every batch.

**Why.** That is how real sources behave: transactional databases are read
with change data capture (Debezium, Datastream), while reference data often
comes from a vendor feed as a full file. Doing both shows when each pattern fits.

**Consequences.** Silver needs two techniques: a conditional MERGE ordered by
log sequence number (CDC) and a snapshot comparison (full load) that detects
changed and disappeared rows. A circuit breaker stops a broken snapshot from
"delisting" the whole catalogue.
