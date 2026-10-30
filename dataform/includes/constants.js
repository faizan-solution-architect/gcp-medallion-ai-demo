// Shared constants for every SQLX file. Anything exported here is available
// in SQLX as `constants.<name>` (Dataform makes each includes/ file a global).

const vars = dataform.projectConfig.vars;
const BUCKET = vars.landing_bucket;

// The five entities that arrive from the source system.
const ENTITIES = ["customers", "orders", "order_items", "products", "reviews"];

// OPTIONS lines for an external table that reads landing/<folder>/ingest_date=YYYY-MM-DD/*.
function landingUris(folder) {
  return `uris = ['gs://${BUCKET}/landing/${folder}/*'],
  hive_partition_uri_prefix = 'gs://${BUCKET}/landing/${folder}'`;
}

// Expression that pulls the batch id (b000001, b000002 ...) out of a file name.
const BATCH_FROM_FILE = "REGEXP_EXTRACT(_FILE_NAME, r'batch=(b[0-9]+)')";

module.exports = { vars, BUCKET, ENTITIES, landingUris, BATCH_FROM_FILE };
