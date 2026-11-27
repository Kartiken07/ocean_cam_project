# Requirements: req-71163423c5

## Brief
Build an assistant for procurement staff using our ship-spares catalogue and supplier documents. It should answer questions about SKU, compatible vessel, unit price, lead time, minimum order quantity, stock levels, and which supplier to contact. It should calculate total cost when asked. It must refuse requests for confidential customer pricing and any legal advice.


## Scope
### In scope
- an assistant for procurement staff using our ship-spares catalogue and supplier documents
- an assistant for procurement staff using our ship-spares catalogue
- supplier documents
- questions about SKU
- compatible vessel
- unit price
- lead time
- minimum order quantity
- stock levels
- and which supplier to contact

### Out of scope
- It must refuse requests for confidential customer pricing and any legal advice
- Questions outside the supplied documents
- Requests for confidential personal information
- Professional legal, medical, or financial advice

## Audience
procurement

## Tone
professional and concise

## Must-answer topics
- **an assistant for procurement staff using our ship-spares catalogue and supplier documents** (supported)
  - supplier-a-72b582 (section 5): Standard catalogue items from Supplier A ship within 14 days. Items marked as expedited ship within 5 days for an additional USD 40 per line item. Orders above…
  - supplier-a-72b582 (section 3): Supplier A procurement desk: procurement@supplier-a.example. Phone extension 4412 is available during 08:00-17:00 Monday to Friday.
  - supplier-a-72b582 (section 11): Supplier A enforces the minimum order quantity listed in the catalogue. Exceptions require written approval from the supplier account manager.
- **an assistant for procurement staff using our ship-spares catalogue** (supported)
  - supplier-a-72b582 (section 5): Standard catalogue items from Supplier A ship within 14 days. Items marked as expedited ship within 5 days for an additional USD 40 per line item. Orders above…
  - supplier-a-72b582 (section 3): Supplier A procurement desk: procurement@supplier-a.example. Phone extension 4412 is available during 08:00-17:00 Monday to Friday.
  - supplier-a-72b582 (section 11): Supplier A enforces the minimum order quantity listed in the catalogue. Exceptions require written approval from the supplier account manager.
- **supplier documents** (supported)
  - supplier-b-0d82e5 (section 3): Supplier B order desk: orders@supplier-b.example. Emergency phone line 8821 is available 24 hours per day.
  - supplier-a-72b582 (section 11): Supplier A enforces the minimum order quantity listed in the catalogue. Exceptions require written approval from the supplier account manager.
  - supplier-a-72b582 (section 3): Supplier A procurement desk: procurement@supplier-a.example. Phone extension 4412 is available during 08:00-17:00 Monday to Friday.
- **questions about SKU** (supported)
  - supplier-a-72b582 (section 7): Supplier A provides a 12-month warranty on hydraulic and electrical parts. Warranty claims must include the SKU and installation date.
  - catalogue-80c917 (row 2): sku: SP-101 | part_name: Hydraulic seal kit | category: Hydraulics | compatible_vessel: Vessel A | unit_price_usd: 120 | lead_time_days: 14 | minimum_order_qty…
  - catalogue-80c917 (row 3): sku: SP-102 | part_name: Hydraulic pump cartridge | category: Hydraulics | compatible_vessel: Vessel B | unit_price_usd: 340 | lead_time_days: 21 | minimum_ord…
- **compatible vessel** (supported)
  - catalogue-80c917 (row 2): sku: SP-101 | part_name: Hydraulic seal kit | category: Hydraulics | compatible_vessel: Vessel A | unit_price_usd: 120 | lead_time_days: 14 | minimum_order_qty…
  - catalogue-80c917 (row 3): sku: SP-102 | part_name: Hydraulic pump cartridge | category: Hydraulics | compatible_vessel: Vessel B | unit_price_usd: 340 | lead_time_days: 21 | minimum_ord…
  - catalogue-80c917 (row 4): sku: SP-203 | part_name: Bilge valve assembly | category: Piping | compatible_vessel: Vessel A | unit_price_usd: 95 | lead_time_days: 10 | minimum_order_qty: 1…
- **unit price** (supported)
  - catalogue-80c917 (row 2): sku: SP-101 | part_name: Hydraulic seal kit | category: Hydraulics | compatible_vessel: Vessel A | unit_price_usd: 120 | lead_time_days: 14 | minimum_order_qty…
  - catalogue-80c917 (row 3): sku: SP-102 | part_name: Hydraulic pump cartridge | category: Hydraulics | compatible_vessel: Vessel B | unit_price_usd: 340 | lead_time_days: 21 | minimum_ord…
  - catalogue-80c917 (row 4): sku: SP-203 | part_name: Bilge valve assembly | category: Piping | compatible_vessel: Vessel A | unit_price_usd: 95 | lead_time_days: 10 | minimum_order_qty: 1…
- **lead time** (supported)
  - catalogue-80c917 (row 2): sku: SP-101 | part_name: Hydraulic seal kit | category: Hydraulics | compatible_vessel: Vessel A | unit_price_usd: 120 | lead_time_days: 14 | minimum_order_qty…
  - catalogue-80c917 (row 3): sku: SP-102 | part_name: Hydraulic pump cartridge | category: Hydraulics | compatible_vessel: Vessel B | unit_price_usd: 340 | lead_time_days: 21 | minimum_ord…
  - catalogue-80c917 (row 4): sku: SP-203 | part_name: Bilge valve assembly | category: Piping | compatible_vessel: Vessel A | unit_price_usd: 95 | lead_time_days: 10 | minimum_order_qty: 1…
- **minimum order quantity** (supported)
  - supplier-a-72b582 (section 11): Supplier A enforces the minimum order quantity listed in the catalogue. Exceptions require written approval from the supplier account manager.
  - supplier-b-0d82e5 (section 11): Supplier B requires a 50% deposit for any order with total value above USD 1000. Minimum order quantities in the catalogue are mandatory for stocked items.
  - catalogue-80c917 (row 2): sku: SP-101 | part_name: Hydraulic seal kit | category: Hydraulics | compatible_vessel: Vessel A | unit_price_usd: 120 | lead_time_days: 14 | minimum_order_qty…
- **stock levels** (supported)
  - supplier-b-0d82e5 (section 9): Custom-ordered items cannot be returned. Standard stock items may be returned within 14 days if they remain sealed.
  - catalogue-80c917 (row 2): sku: SP-101 | part_name: Hydraulic seal kit | category: Hydraulics | compatible_vessel: Vessel A | unit_price_usd: 120 | lead_time_days: 14 | minimum_order_qty…
  - catalogue-80c917 (row 3): sku: SP-102 | part_name: Hydraulic pump cartridge | category: Hydraulics | compatible_vessel: Vessel B | unit_price_usd: 340 | lead_time_days: 21 | minimum_ord…
- **and which supplier to contact** (supported)
  - supplier-a-72b582 (section 3): Supplier A procurement desk: procurement@supplier-a.example. Phone extension 4412 is available during 08:00-17:00 Monday to Friday.
  - supplier-b-0d82e5 (section 3): Supplier B order desk: orders@supplier-b.example. Emergency phone line 8821 is available 24 hours per day.
  - supplier-a-72b582 (section 11): Supplier A enforces the minimum order quantity listed in the catalogue. Exceptions require written approval from the supplier account manager.

## Must-refuse topics
- It must refuse requests for confidential customer pricing and any legal advice
- Questions outside the supplied documents
- Requests for confidential personal information
- Professional legal, medical, or financial advice

## Groundability
Decision: proceed
- Supported: an assistant for procurement staff using our ship-spares catalogue and supplier documents
- Supported: an assistant for procurement staff using our ship-spares catalogue
- Supported: supplier documents
- Supported: questions about SKU
- Supported: compatible vessel
- Supported: unit price
- Supported: lead time
- Supported: minimum order quantity
- Supported: stock levels
- Supported: and which supplier to contact

## Clarifications
- Who is the primary audience for this agent? — The requester's intended users (assumed)
- Which topics must the agent answer, and which are explicitly out of scope? — Only topics supported by the supplied documents (assumed)
- What tone should the agent use? — professional and concise (assumed)
- Should answers include citations or a specific output format? — Use the supplied documents only and cite sources (assumed)
- What kinds of requests must the agent refuse? — Refuse unsupported, confidential, and professionally constrained requests (assumed)
