# Synthetic Dataset Schema

Use CSV files. One file per business and sector.

## Common columns
- business_id
- date (YYYY-MM-DD)
- sector (retail, logistics, manufacturing)

## Retail
- store_id
- product_id
- product_name
- category
- quantity_sold
- unit_price
- unit_cost
- revenue
- inventory_level
- promotion (yes/no)

## Logistics
- shipment_id
- route_id
- origin
- destination
- vehicle_id
- distance_km
- load_kg
- capacity_kg
- fuel_cost
- delivery_time_hours
- on_time (yes/no)

## Manufacturing
- plant_id
- machine_id
- product_id
- production_order_id
- units_produced
- defect_count
- cycle_time_minutes
- downtime_minutes
- material_cost
- labor_cost
- energy_cost

## Notes
- Column names must match exactly.
- Dates must use YYYY-MM-DD.
- Numeric fields must use plain numbers (no commas).
- Upload via POST /api/v1/imports with business_id and file.
- The API counts rows and stores the import record.

## Included fictional manufacturing datasets

- `sample_businesses/acme_machining.csv`
- `sample_businesses/brightwater_fabrication.csv`
- `synthetic/manufacturing_orders.csv`

These CSV files are fictional examples for onboarding and ingestion testing.