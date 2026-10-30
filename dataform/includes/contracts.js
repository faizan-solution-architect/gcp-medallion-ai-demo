// Data contracts: the agreed shape of each source entity.
// - columns:  every field the source is allowed to send
// - required: fields that must be present and non-null (else the row is quarantined)
// Anything the source sends that is NOT listed in `columns` is recorded in
// ops.schema_drift as a warning, so you notice new fields without breaking the run.

module.exports = {
  customers: {
    owner: "source: e-commerce platform (users table)",
    key: "customer_id",
    columns: ["customer_id", "first_name", "last_name", "email", "age", "gender",
              "street_address", "postal_code", "city", "state", "country",
              "traffic_source", "created_at"],
    required: ["customer_id", "created_at"],
  },
  orders: {
    owner: "source: e-commerce platform (orders table)",
    key: "order_id",
    columns: ["order_id", "customer_id", "status", "gender", "num_of_item",
              "created_at", "shipped_at", "delivered_at", "returned_at"],
    required: ["order_id", "customer_id", "status", "created_at"],
  },
  order_items: {
    owner: "source: e-commerce platform (order_items table)",
    key: "order_item_id",
    columns: ["order_item_id", "order_id", "customer_id", "product_id", "inventory_item_id",
              "status", "sale_price", "created_at", "shipped_at", "delivered_at", "returned_at"],
    required: ["order_item_id", "order_id", "product_id", "sale_price", "created_at"],
  },
  products: {
    owner: "source: vendor product feed (daily full snapshot)",
    key: "product_id",
    columns: ["product_id", "name", "brand", "category", "department", "sku",
              "cost", "retail_price", "distribution_center_id"],
    required: ["product_id", "retail_price"],
  },
  reviews: {
    owner: "source: reviews service",
    key: "review_id",
    columns: ["review_id", "order_item_id", "order_id", "customer_id", "product_id",
              "rating", "review_text", "created_at", "updated_at"],
    required: ["review_id", "product_id", "rating", "created_at"],
  },
};
