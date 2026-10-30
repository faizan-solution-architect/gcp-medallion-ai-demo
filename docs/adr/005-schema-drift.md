# ADR 005: Schema drift is a warning, not a failure

**Decision.** Fields the source sends that are not in the data contract
(`dataform/includes/contracts.js`) are logged in `ops.schema_drift` and kept in
bronze, but ignored downstream until the contract is updated. Missing
REQUIRED fields quarantine the row.

**Why.** Breaking the pipeline for an additive change punishes consumers for a
harmless event; silently passing new fields through makes the model drift
without review. Logging + contract update is the controlled middle path.
