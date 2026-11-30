-- ==============================================================================
-- SMARTSTOCK PRODUCTION MIGRATION: AUTH TRIGGERS, MULTI-TENANT ISOLATION & RLS
-- ==============================================================================

-- 1. Helper function for tenant verification
CREATE OR REPLACE FUNCTION public.user_has_shop_access(check_shop_id UUID)
RETURNS BOOLEAN AS $$
BEGIN
    RETURN EXISTS (
        SELECT 1 FROM public.shop_members
        WHERE shop_id = check_shop_id
          AND user_id = auth.uid()
    );
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- 2. Auth Trigger: Automatically create Profile, Shop, and Owner Membership on signup
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER AS $$
DECLARE
    new_shop_id UUID;
    v_store_name TEXT;
    v_store_code TEXT;
BEGIN
    -- 1. Insert Profile
    INSERT INTO public.profiles (id, email, full_name, role)
    VALUES (
        NEW.id,
        NEW.email,
        COALESCE(NEW.raw_user_meta_data->>'full_name', NEW.raw_user_meta_data->>'manager', 'Store Owner'),
        'owner'
    )
    ON CONFLICT (id) DO UPDATE SET 
        email = EXCLUDED.email,
        full_name = COALESCE(EXCLUDED.full_name, profiles.full_name);

    -- 2. Check if user already belongs to a shop (e.g. invited or pre-seeded)
    SELECT shop_id INTO new_shop_id FROM public.shop_members WHERE user_id = NEW.id LIMIT 1;
    
    IF new_shop_id IS NULL THEN
        -- Special case: owner@sharmakirana.in links to STORE-402
        IF LOWER(NEW.email) = 'owner@sharmakirana.in' THEN
            SELECT id INTO new_shop_id FROM public.shops WHERE store_code = 'STORE-402';
        END IF;

        IF new_shop_id IS NULL THEN
            v_store_name := COALESCE(NEW.raw_user_meta_data->>'store_name', NEW.raw_user_meta_data->>'store', 'My Retail Store');
            v_store_code := 'SHOP-' || UPPER(SUBSTRING(MD5(NEW.id::text) FROM 1 FOR 6));

            INSERT INTO public.shops (name, store_code, currency, owner_id, settings)
            VALUES (
                v_store_name,
                v_store_code,
                'INR',
                NEW.id,
                '{"auto_reorder": false, "default_service_level": 0.95, "lead_time_days": 7}'::jsonb
            )
            RETURNING id INTO new_shop_id;
        END IF;

        -- Add User as Owner in shop_members
        INSERT INTO public.shop_members (shop_id, user_id, role)
        VALUES (new_shop_id, NEW.id, 'owner')
        ON CONFLICT (shop_id, user_id) DO NOTHING;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- Recreate trigger on auth.users
DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- 3. Dedicated Diagnostic Table for Developer Diagnostic Screen
CREATE TABLE IF NOT EXISTS public.system_diagnostics (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shop_id UUID REFERENCES public.shops(id) ON DELETE CASCADE,
    tested_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    test_type TEXT NOT NULL,
    payload JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.system_diagnostics ENABLE ROW LEVEL SECURITY;

-- 4. Enable RLS on all business tables
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shops ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shop_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.suppliers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.products ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.stock_movements ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sales_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sales_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.purchase_orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.purchase_order_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.inventory_insights ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.activity_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.anomaly_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.import_batches ENABLE ROW LEVEL SECURITY;

-- 5. Drop outdated permissive policies
DROP POLICY IF EXISTS "Public read shops" ON public.shops;
DROP POLICY IF EXISTS "Public read products" ON public.products;
DROP POLICY IF EXISTS "Public read categories" ON public.categories;
DROP POLICY IF EXISTS "Public read suppliers" ON public.suppliers;
DROP POLICY IF EXISTS "Public read insights" ON public.inventory_insights;
DROP POLICY IF EXISTS "Public read purchase orders" ON public.purchase_orders;
DROP POLICY IF EXISTS "Public read notifications" ON public.notifications;

DROP POLICY IF EXISTS "Auth write products" ON public.products;
DROP POLICY IF EXISTS "Auth write stock movements" ON public.stock_movements;
DROP POLICY IF EXISTS "Auth write purchase orders" ON public.purchase_orders;
DROP POLICY IF EXISTS "Auth write sales" ON public.sales_transactions;
DROP POLICY IF EXISTS "Auth write insights" ON public.inventory_insights;

-- 6. Strict Multi-Tenant Policies (Scoped to authenticated user's shop membership)

-- Profiles: Users see/edit their own profile
DROP POLICY IF EXISTS profiles_self_access ON public.profiles;
CREATE POLICY profiles_self_access ON public.profiles
    FOR ALL USING (id = auth.uid());

-- Shops: Users see and edit their own shop
DROP POLICY IF EXISTS shops_tenant_isolation ON public.shops;
CREATE POLICY shops_tenant_isolation ON public.shops
    FOR ALL USING (
        id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
        OR owner_id = auth.uid()
    );

-- Shop Members: Users see their own shop memberships (non-recursive)
DROP POLICY IF EXISTS shop_members_isolation ON public.shop_members;
CREATE POLICY shop_members_isolation ON public.shop_members
    FOR ALL USING (user_id = auth.uid());

-- Products: Isolated to user's shop
DROP POLICY IF EXISTS products_tenant_isolation ON public.products;
CREATE POLICY products_tenant_isolation ON public.products
    FOR ALL USING (
        shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
    );

-- Sales Transactions: Isolated to user's shop
DROP POLICY IF EXISTS sales_transactions_tenant_isolation ON public.sales_transactions;
CREATE POLICY sales_transactions_tenant_isolation ON public.sales_transactions
    FOR ALL USING (
        shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
    );

-- Sales Items: Belongs to transaction within user's shop
DROP POLICY IF EXISTS sales_items_tenant_isolation ON public.sales_items;
CREATE POLICY sales_items_tenant_isolation ON public.sales_items
    FOR ALL USING (
        transaction_id IN (
            SELECT id FROM public.sales_transactions 
            WHERE shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
        )
    );

-- Stock Movements: Isolated to user's shop
DROP POLICY IF EXISTS stock_movements_tenant_isolation ON public.stock_movements;
CREATE POLICY stock_movements_tenant_isolation ON public.stock_movements
    FOR ALL USING (
        shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
    );

-- Purchase Orders: Isolated to user's shop
DROP POLICY IF EXISTS purchase_orders_tenant_isolation ON public.purchase_orders;
CREATE POLICY purchase_orders_tenant_isolation ON public.purchase_orders
    FOR ALL USING (
        shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
    );

-- Purchase Order Items: Belongs to purchase order within user's shop
DROP POLICY IF EXISTS purchase_order_items_tenant_isolation ON public.purchase_order_items;
CREATE POLICY purchase_order_items_tenant_isolation ON public.purchase_order_items
    FOR ALL USING (
        purchase_order_id IN (
            SELECT id FROM public.purchase_orders 
            WHERE shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
        )
    );

-- Suppliers: Isolated to user's shop
DROP POLICY IF EXISTS suppliers_tenant_isolation ON public.suppliers;
CREATE POLICY suppliers_tenant_isolation ON public.suppliers
    FOR ALL USING (
        shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
    );

-- Categories: Isolated to user's shop
DROP POLICY IF EXISTS categories_tenant_isolation ON public.categories;
CREATE POLICY categories_tenant_isolation ON public.categories
    FOR ALL USING (
        shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
    );

-- Inventory Insights: Isolated to user's shop
DROP POLICY IF EXISTS inventory_insights_tenant_isolation ON public.inventory_insights;
CREATE POLICY inventory_insights_tenant_isolation ON public.inventory_insights
    FOR ALL USING (
        shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
    );

-- Notifications: Isolated to user
DROP POLICY IF EXISTS notifications_tenant_isolation ON public.notifications;
CREATE POLICY notifications_tenant_isolation ON public.notifications
    FOR ALL USING (
        user_id = auth.uid()
        OR shop_id IN (SELECT shop_id FROM public.shop_members WHERE user_id = auth.uid())
    );

-- Diagnostics: Write and read test rows
DROP POLICY IF EXISTS system_diagnostics_isolation ON public.system_diagnostics;
CREATE POLICY system_diagnostics_isolation ON public.system_diagnostics
    FOR ALL USING (
        tested_by = auth.uid() OR auth.uid() IS NOT NULL
    );
