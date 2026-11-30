-- SmartStock Migration: Customers, Inventory Movements, Anomalies & Import Batches
-- Safe additive migration matching app/db.py and supabase/complete_setup.sql

ALTER TABLE IF EXISTS public.products
  ADD COLUMN IF NOT EXISTS barcode TEXT DEFAULT '',
  ADD COLUMN IF NOT EXISTS brand TEXT DEFAULT '',
  ADD COLUMN IF NOT EXISTS unit_of_measurement TEXT DEFAULT 'unit',
  ADD COLUMN IF NOT EXISTS tax_pct NUMERIC(5,2) DEFAULT 0.0;

ALTER TABLE IF EXISTS public.sales_transactions
  ADD COLUMN IF NOT EXISTS invoice_number TEXT DEFAULT '',
  ADD COLUMN IF NOT EXISTS discount NUMERIC(12,2) DEFAULT 0.0,
  ADD COLUMN IF NOT EXISTS tax NUMERIC(12,2) DEFAULT 0.0,
  ADD COLUMN IF NOT EXISTS sales_channel TEXT DEFAULT 'POS',
  ADD COLUMN IF NOT EXISTS return_status TEXT DEFAULT 'completed',
  ADD COLUMN IF NOT EXISTS idempotency_key TEXT;

CREATE TABLE IF NOT EXISTS public.customers (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shop_id UUID NOT NULL REFERENCES public.shops(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  phone TEXT DEFAULT '',
  email TEXT DEFAULT '',
  address TEXT DEFAULT '',
  total_spend NUMERIC(12,2) DEFAULT 0.0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.anomaly_logs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shop_id UUID NOT NULL REFERENCES public.shops(id) ON DELETE CASCADE,
  product_id UUID REFERENCES public.products(id) ON DELETE SET NULL,
  sku TEXT DEFAULT '',
  product_name TEXT NOT NULL,
  anomaly_date DATE NOT NULL,
  metric_value NUMERIC(12,2) DEFAULT 0.0,
  expected_value NUMERIC(12,2) DEFAULT 0.0,
  z_score NUMERIC(8,4) DEFAULT 0.0,
  iqr_flag BOOLEAN DEFAULT FALSE,
  severity TEXT DEFAULT 'medium',
  anomaly_type TEXT DEFAULT 'demand_spike',
  explanation TEXT DEFAULT '',
  recommended_action TEXT DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.import_batches (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shop_id UUID NOT NULL REFERENCES public.shops(id) ON DELETE CASCADE,
  mode TEXT NOT NULL,
  file_names JSONB NOT NULL DEFAULT '[]'::jsonb,
  summary JSONB NOT NULL DEFAULT '{}'::jsonb,
  rollback_snapshots JSONB NOT NULL DEFAULT '[]'::jsonb,
  status TEXT DEFAULT 'completed',
  rolled_back BOOLEAN DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.anomaly_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.import_batches ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS customers_shop_isolation ON public.customers;
CREATE POLICY customers_shop_isolation ON public.customers
  FOR ALL USING (shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid()));

DROP POLICY IF EXISTS anomaly_logs_shop_isolation ON public.anomaly_logs;
CREATE POLICY anomaly_logs_shop_isolation ON public.anomaly_logs
  FOR ALL USING (shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid()));

DROP POLICY IF EXISTS import_batches_shop_isolation ON public.import_batches;
CREATE POLICY import_batches_shop_isolation ON public.import_batches
  FOR ALL USING (shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid()));

CREATE UNIQUE INDEX IF NOT EXISTS idx_products_shop_sku_unique
  ON public.products(shop_id, sku) WHERE sku IS NOT NULL AND sku <> '';
