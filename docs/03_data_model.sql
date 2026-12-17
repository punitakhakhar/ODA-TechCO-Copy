-- Target relational model (PostgreSQL). One schema per microservice = database-per-service.
CREATE SCHEMA party;  CREATE SCHEMA catalog; CREATE SCHEMA ordering; CREATE SCHEMA fulfillment;
CREATE SCHEMA usage;  CREATE SCHEMA billing; CREATE SCHEMA payment;  CREATE SCHEMA trouble; CREATE SCHEMA interaction;

CREATE TABLE party.customer (id text PRIMARY KEY, name text NOT NULL, email text, phone text, street text, city text,
  pincode text NOT NULL, credit_score int, segment text, status text DEFAULT 'active', created_at timestamptz DEFAULT now());
CREATE TABLE party.billing_account (id text PRIMARY KEY, customer_id text NOT NULL REFERENCES party.customer(id),
  bill_cycle_day int DEFAULT 1, payment_method text, autopay boolean DEFAULT false, credit_limit numeric(12,2),
  status text CHECK (status IN ('active','collection','writtenOff')), dunning_level int DEFAULT 0);

CREATE TABLE catalog.product_offering (id text PRIMARY KEY, name text, category text, description text, lifecycle_status text,
  cfs text, rfs text[], allowances jsonb, usage_rates jsonb, discount jsonb, prerequisite_category text);
CREATE TABLE catalog.product_offering_price (id serial PRIMARY KEY, offering_id text REFERENCES catalog.product_offering(id),
  name text, price_type text CHECK (price_type IN ('oneTime','recurring')), amount numeric(12,2), period text);

CREATE TABLE ordering.product_order (id text PRIMARY KEY, customer_id text, billing_account_id text, pincode text, channel text,
  state text, initial_bill_id text, service_order_id text, fallout jsonb, created_at timestamptz, completed_at timestamptz);
CREATE TABLE ordering.product_order_item (order_id text REFERENCES ordering.product_order(id), item_id text, action text,
  offering_id text, one_time_price numeric(12,2), recurring_price numeric(12,2), state text, product_id text, PRIMARY KEY(order_id,item_id));
CREATE TABLE ordering.order_milestone (order_id text, seq int, step text, lane text, status text, detail text, at timestamptz, PRIMARY KEY(order_id,seq));

CREATE TABLE fulfillment.service_order (id text PRIMARY KEY, product_order_id text, state text, fallout jsonb, attempts int);
CREATE TABLE fulfillment.resource_order (id text PRIMARY KEY, service_order_id text REFERENCES fulfillment.service_order(id), state text);
CREATE TABLE fulfillment.product (id text PRIMARY KEY, offering_id text, customer_id text, billing_account_id text, product_order_id text,
  status text CHECK (status IN ('active','suspended','terminated')), start_date date, characteristics jsonb);
CREATE TABLE fulfillment.service (id text PRIMARY KEY, product_id text REFERENCES fulfillment.product(id), name text, state text, config_issue text);
CREATE TABLE fulfillment.resource (id text PRIMARY KEY, service_id text, product_id text, type text, name text, status text,
  operational_state text CHECK (operational_state IN ('enable','degraded','disable')), firmware text);
CREATE TABLE fulfillment.service_test (id text PRIMARY KEY, product_id text, overall text, results jsonb, at timestamptz);

CREATE TABLE usage.usage (id text PRIMARY KEY, product_id text, billing_account_id text, usage_type text, quantity numeric(14,3),
  unit text, usage_date date, period char(7), status text);
CREATE INDEX ON usage.usage (product_id, period);

CREATE TABLE billing.customer_bill (id text PRIMARY KEY, billing_account_id text, customer_id text, bill_type text, period char(7),
  product_order_id text, bill_date date, payment_due_date date, sub_total numeric(12,2), tax_amount numeric(12,2),
  total_amount numeric(12,2), amount_due numeric(12,2), state text, validation_errors text[],
  UNIQUE (billing_account_id, bill_type, period));
CREATE TABLE billing.applied_customer_billing_rate (id text PRIMARY KEY, bill_id text REFERENCES billing.customer_bill(id),
  charge_type text CHECK (charge_type IN ('oneTime','recurring','usage','discount','adjustment')), name text, product_id text,
  quantity numeric(14,4), unit text, unit_rate numeric(12,4), amount numeric(12,2));
CREATE TABLE billing.bill_inquiry (id text PRIMARY KEY, bill_id text REFERENCES billing.customer_bill(id), customer_id text,
  description text, disputed_amount numeric(12,2), state text, resolution text, trouble_ticket_id text);

CREATE TABLE payment.payment (id text PRIMARY KEY, bill_id text, customer_id text, amount numeric(12,2), method text, status text, gateway_ref text, paid_at timestamptz);
CREATE TABLE payment.collection_case (id text PRIMARY KEY, bill_id text, billing_account_id text, dunning_level int, state text, outcome text, history jsonb);
CREATE TABLE payment.ledger_entry (id text PRIMARY KEY, entry_type text, gl_account text, amount numeric(12,2), reference text, billing_account_id text, posted_at timestamptz);

CREATE TABLE trouble.trouble_ticket (id text PRIMARY KEY, customer_id text, product_id text, ticket_type text, category text,
  state text, severity text, diagnosis jsonb, resolution text, attempts int, workflow jsonb, created_at timestamptz, closed_at timestamptz);
CREATE TABLE trouble.alarm (id text PRIMARY KEY, resource_id text, severity text, probable_cause text, state text, trouble_ticket_id text);
CREATE TABLE trouble.service_problem (id text PRIMARY KEY, trouble_ticket_id text, product_id text, state text, root_cause jsonb);
CREATE TABLE trouble.resource_trouble (id text PRIMARY KEY, trouble_ticket_id text, resource_id text, state text, cause text, created_at timestamptz);
CREATE TABLE trouble.problem (id text PRIMARY KEY, resource_id text, occurrences int, root_cause text, state text, change_request_id text);
CREATE TABLE trouble.change_request (id text PRIMARY KEY, problem_id text, resource_id text, description text, risk text,
  rollback_plan text, window_text text, state text, approver text, implemented_at timestamptz);

CREATE TABLE interaction.party_interaction (id text PRIMARY KEY, customer_id text, channel text, subject text, message text, ref_type text, ref_id text, at timestamptz);
CREATE TABLE interaction.event (id text PRIMARY KEY, event_type text, source text, payload jsonb, at timestamptz);
