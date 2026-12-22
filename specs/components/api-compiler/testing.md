# API Compiler — Testing

Criteria that say "the shop manifest" mean a `manifest-types` `Manifest`
of package `shop` with these `entity` nodes, in this order, every other
field at its default:

- `app_user`: `user_id` bigint; `handle` string(40); `email`
  string(320) with classification `pii`; `is_admin` boolean. Primary key
  `user_id`; a unique key on `handle` and one on `email`.
- `price`: `product_id` bigint; `day` date; `amount` decimal(10,0).
  Primary key `[product_id, day]`; a foreign key on `product_id` to
  `product`.
- `product`: `product_id` bigint; `slug` string(80); `name`
  string(200); `kind` string(20) with accepted values `book` and
  `record`. Primary key `product_id`; a unique key on
  `slug`.
