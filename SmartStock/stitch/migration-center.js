/**
 * SmartStock — Intelligent Business Data Import & Migration Center + Data Export Center
 * Supports multi-file CSV / XLSX / XLS uploads, AI-assisted column mapping, validation,
 * historical SKU reconciliation, 3 import modes, idempotent batch commits, rollback, and exports.
 */
(function (window) {
    let migrationState = {
        step: 1,
        mode: 'initial_migration',
        files: [],        // { fileName, sheetName, headers, rows, analysis, entityType, mappings }
        validation: null, // response from /api/v1/user/import/validate
        commitResult: null
    };

    const ALL_CANONICAL_FIELDS = [
        { value: '', label: '— Ignore / Unmapped —' },
        { value: 'sku', label: 'SKU / Item Code' },
        { value: 'product_name', label: 'Product Name' },
        { value: 'barcode', label: 'Barcode / EAN' },
        { value: 'brand', label: 'Brand' },
        { value: 'category', label: 'Category' },
        { value: 'unit_of_measurement', label: 'Unit of Measure (UOM)' },
        { value: 'selling_price', label: 'Selling Price (₹)' },
        { value: 'purchase_cost', label: 'Purchase Cost (₹)' },
        { value: 'tax_pct', label: 'Tax / GST %' },
        { value: 'current_stock', label: 'Current Stock On Hand' },
        { value: 'reorder_point', label: 'Reorder Point' },
        { value: 'safety_stock', label: 'Safety Stock' },
        { value: 'lead_time_days', label: 'Lead Time (Days)' },
        { value: 'supplier', label: 'Supplier Name' },
        { value: 'sale_date', label: 'Sale Date / Timestamp' },
        { value: 'invoice_number', label: 'Invoice / Bill Number' },
        { value: 'qty_sold', label: 'Quantity Sold' },
        { value: 'discount', label: 'Discount (₹)' },
        { value: 'tax', label: 'Tax Amount (₹)' },
        { value: 'line_total', label: 'Line Total / Sale Amount (₹)' },
        { value: 'payment_method', label: 'Payment Method' },
        { value: 'sales_channel', label: 'Sales Channel' },
        { value: 'return_status', label: 'Return Status' },
        { value: 'po_number', label: 'PO Number' },
        { value: 'purchase_date', label: 'Purchase Date' },
        { value: 'qty_purchased', label: 'Quantity Purchased' },
        { value: 'total_cost', label: 'Total Purchase Cost (₹)' },
        { value: 'received_qty', label: 'Received Quantity' },
        { value: 'payment_status', label: 'Payment Status' },
        { value: 'supplier_name', label: 'Supplier Name (Directory)' },
        { value: 'customer_name', label: 'Customer Name' },
        { value: 'phone', label: 'Phone Number' },
        { value: 'email', label: 'Email' },
        { value: 'address', label: 'Address' },
        { value: 'hub', label: 'Logistics Hub' },
        { value: 'total_spend', label: 'Customer Total Spend (₹)' },
        { value: 'movement_date', label: 'Movement Date' },
        { value: 'movement_type', label: 'Movement Type' },
        { value: 'qty_delta', label: 'Quantity Delta (+/-)' },
        { value: 'reference_id', label: 'Reference ID' },
        { value: 'notes', label: 'Notes' }
    ];

    function getApiBase() {
        return (window.SmartStock && window.SmartStock.config && window.SmartStock.config.apiBaseUrl)
            || (window.__SMARTSTOCK_CONFIG__ && window.__SMARTSTOCK_CONFIG__.API_BASE_URL)
            || (window.location && window.location.hostname ? `${window.location.protocol}//${window.location.hostname}:8000` : 'http://localhost:8000');
    }

    function getHeaders(extra = {}) {
        if (window.SmartStock && typeof window.SmartStock.getAuthHeaders === 'function') {
            return window.SmartStock.getAuthHeaders(extra);
        }
        const tok = localStorage.getItem('smartstock_token');
        return tok ? { 'Authorization': `Bearer ${tok}`, ...extra } : extra;
    }

    function esc(s) {
        if (window.SmartStock && typeof window.SmartStock.escapeHtml === 'function') {
            return window.SmartStock.escapeHtml(String(s ?? ''));
        }
        return String(s ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function neutralizeFormula(val) {
        const s = String(val ?? '');
        const trimmed = s.trimStart();
        if ((trimmed.length > 0 && ['=', '+', '-', '@'].includes(trimmed[0])) || (s.length > 0 && ['\t', '\r', '\n'].includes(s[0]))) {
            return "'" + s;
        }
        return s;
    }

    function parseCsvText(text) {
        // Strip UTF-8 BOM if present
        const clean = text.replace(/^\uFEFF/, '');
        const lines = clean.split(/\r?\n/).filter(l => l.trim().length > 0);
        if (lines.length === 0) return { headers: [], rows: [] };
        const parseLine = (line) => {
            if (window.SmartStock && typeof window.SmartStock.parseCSVLine === 'function') {
                return window.SmartStock.parseCSVLine(line);
            }
            const res = [];
            let cur = '';
            let inQ = false;
            for (let i = 0; i < line.length; i++) {
                const ch = line[i];
                if (ch === '"') inQ = !inQ;
                else if (ch === ',' && !inQ) { res.push(cur.trim()); cur = ''; }
                else cur += ch;
            }
            res.push(cur.trim());
            return res;
        };
        const headers = parseLine(lines[0]).map(h => h.replace(/^"|"$/g, '').trim());
        const rows = [];
        for (let i = 1; i < lines.length; i++) {
            const cols = parseLine(lines[i]);
            const obj = {};
            headers.forEach((h, idx) => {
                obj[h] = cols[idx] !== undefined ? String(cols[idx]).replace(/^"|"$/g, '').trim() : '';
            });
            rows.push(obj);
        }
        return { headers, rows };
    }

    async function ensureSheetJS() {
        if (window.XLSX) return true;
        return new Promise((resolve) => {
            const s = document.createElement('script');
            s.src = 'https://cdn.sheetjs.com/xlsx-0.20.2/package/dist/xlsx.full.min.js';
            s.onload = () => resolve(true);
            s.onerror = () => resolve(false);
            document.head.appendChild(s);
        });
    }

    async function parseUploadedFile(file) {
        const lower = file.name.toLowerCase();
        if (lower.endsWith('.xlsx') || lower.endsWith('.xls')) {
            const ok = await ensureSheetJS();
            if (!ok || !window.XLSX) {
                throw new Error('Excel parser failed to load. Please upload CSV or check network.');
            }
            const buf = await file.arrayBuffer();
            const wb = window.XLSX.read(buf, { type: 'array' });
            const sheets = [];
            wb.SheetNames.forEach(sheetName => {
                const ws = wb.Sheets[sheetName];
                const jsonRows = window.XLSX.utils.sheet_to_json(ws, { defval: '', raw: false });
                if (jsonRows.length > 0) {
                    const headers = Object.keys(jsonRows[0]);
                    sheets.push({ fileName: file.name, sheetName, headers, rows: jsonRows });
                }
            });
            return sheets;
        } else {
            const text = await file.text();
            const { headers, rows } = parseCsvText(text);
            return [{ fileName: file.name, sheetName: 'CSV', headers, rows }];
        }
    }

    function downloadSampleTemplate(kind) {
        const templates = {
            products: 'sku,product_name,category,selling_price,purchase_cost,current_stock,reorder_point,supplier\nSKU-001,Aashirvaad Atta 5kg,Groceries & Grains,275,235,28,10,ITC Limited\nSKU-002,Tata Salt 1kg,Oils & Spices,28,22,60,20,Tata Consumer',
            sales: 'invoice_number,sale_date,sku,product_name,qty_sold,selling_price,purchase_cost,payment_method\nINV-1001,2026-11-20,SKU-001,Aashirvaad Atta 5kg,2,275,235,UPI\nINV-1002,2026-11-21,SKU-002,Tata Salt 1kg,5,28,22,Cash',
            purchases: 'po_number,purchase_date,supplier,sku,product_name,qty_purchased,purchase_cost,total_cost\nPO-501,2026-11-15,ITC Limited,SKU-001,Aashirvaad Atta 5kg,30,235,7050',
            suppliers: 'supplier_name,category,phone,email,hub,lead_time_days\nITC Limited,Packaged Foods,+91 80 2839 4000,orders@itc.in,Bengaluru Depot,3'
        };
        const content = templates[kind] || templates.products;
        const blob = new Blob([content], { type: 'text/csv;charset=utf-8;' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `smartstock_template_${kind}.csv`;
        a.click();
    }

    function ensureMigrationModal() {
        let modal = document.getElementById('migration-center-modal');
        if (!modal) {
            modal = document.createElement('div');
            modal.id = 'migration-center-modal';
            modal.className = 'fixed inset-0 bg-black/60 z-[75] hidden items-center justify-center p-2 sm:p-4';
            modal.innerHTML = `<div id="migration-center-dialog" class="w-full max-w-4xl rounded-2xl shadow-2xl border ed-rule overflow-hidden flex flex-col max-h-[92vh]" style="background:var(--bg-surface); color:var(--text-primary);"></div>`;
            document.body.appendChild(modal);
        }
        return modal;
    }

    function renderMigrationModal() {
        const dialog = document.getElementById('migration-center-dialog');
        if (!dialog) return;

        const steps = ['1. Upload & Mode', '2. AI Column Mapping', '3. Validate & Reconcile', '4. Migration Summary'];
        const stepperHtml = steps.map((lbl, idx) => {
            const active = migrationState.step === (idx + 1);
            const done = migrationState.step > (idx + 1);
            return `<div class="px-2.5 py-1 rounded-full text-[11px] font-semibold ${active ? 'bg-primary text-on-primary' : (done ? 'ed-badge-success' : 'ed-well')}" style="${!active && !done ? 'color:var(--text-secondary);' : ''}">${lbl}</div>`;
        }).join('');

        let bodyHtml = '';

        if (migrationState.step === 1) {
            bodyHtml = `
                <div class="space-y-4">
                    <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                        ${[
                            { id: 'initial_migration', title: 'Initial Migration', desc: 'Import historical sales, catalog & opening stock.' },
                            { id: 'add_new', title: 'Add New Data', desc: 'Append new records without overwriting existing SKUs.' },
                            { id: 'update_existing', title: 'Update Existing', desc: 'Upsert matching products & stock by SKU.' }
                        ].map(m => `
                            <button type="button" onclick="SmartStockMigration.setMode('${m.id}')"
                                class="p-3 rounded-xl border text-left transition-all cursor-pointer ${migrationState.mode === m.id ? 'border-emerald-700 ring-2 ring-emerald-700/20' : 'ed-rule'}"
                                style="background:var(--bg-subtle);">
                                <div class="text-xs font-bold" style="color:var(--text-primary);">${m.title}</div>
                                <div class="text-[11px] mt-0.5" style="color:var(--text-secondary);">${m.desc}</div>
                            </button>
                        `).join('')}
                    </div>

                    <div class="border-2 border-dashed ed-rule rounded-xl p-6 text-center cursor-pointer hover:border-emerald-700 transition-colors"
                         style="background:var(--bg-subtle);"
                         onclick="document.getElementById('mig-file-input').click()">
                        <span class="material-symbols-outlined text-[36px]" style="color:var(--accent-primary);">cloud_upload</span>
                        <p class="text-sm font-semibold mt-1">Select CSV, XLSX, or XLS Files (Multi-file &amp; Multi-sheet supported)</p>
                        <p class="text-xs mt-1" style="color:var(--text-secondary);">Upload product catalogs, 2–5 years of historical sales, current stock snapshots, purchases, or suppliers.</p>
                        <input id="mig-file-input" type="file" multiple accept=".csv,.xlsx,.xls,text/csv" class="hidden" onchange="SmartStockMigration.handleFilesSelected(this.files)" />
                    </div>

                    ${migrationState.files.length > 0 ? `
                        <div class="space-y-2">
                            <div class="text-xs font-bold uppercase tracking-wider" style="color:var(--text-secondary);">Selected Sheets (${migrationState.files.length})</div>
                            ${migrationState.files.map((f, i) => `
                                <div class="ed-well px-3 py-2 flex items-center justify-between text-xs">
                                    <div><strong>${esc(f.fileName)}</strong> <span style="color:var(--text-secondary);">(${esc(f.sheetName)}) • ${f.rows.length} rows • ${f.headers.length} columns</span></div>
                                    <button type="button" onclick="SmartStockMigration.removeFile(${i})" class="text-xs font-semibold" style="color:var(--status-danger);">Remove</button>
                                </div>
                            `).join('')}
                        </div>
                    ` : ''}

                    <div class="pt-2 border-t ed-rule flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div class="flex flex-wrap items-center gap-2">
                            <span style="color:var(--text-secondary);">Sample Templates:</span>
                            <button type="button" onclick="SmartStockMigration.downloadSampleTemplate('products')" class="font-semibold hover:underline" style="color:var(--accent-primary);">Products CSV</button>
                            <button type="button" onclick="SmartStockMigration.downloadSampleTemplate('sales')" class="font-semibold hover:underline" style="color:var(--accent-primary);">Historical Sales CSV</button>
                            <button type="button" onclick="SmartStockMigration.downloadSampleTemplate('purchases')" class="font-semibold hover:underline" style="color:var(--accent-primary);">Purchases CSV</button>
                            <button type="button" onclick="SmartStockMigration.downloadSampleTemplate('suppliers')" class="font-semibold hover:underline" style="color:var(--accent-primary);">Suppliers CSV</button>
                        </div>
                        <button type="button" ${migrationState.files.length === 0 ? 'disabled' : ''} onclick="SmartStockMigration.goToMapping()"
                            class="ed-btn-primary text-xs ${migrationState.files.length === 0 ? 'opacity-50 cursor-not-allowed' : ''}">
                            Analyze &amp; Map Columns →
                        </button>
                    </div>
                </div>
            `;
        } else if (migrationState.step === 2) {
            bodyHtml = `
                <div class="space-y-5">
                    ${migrationState.files.map((f, fIdx) => `
                        <div class="ed-sheet p-4 space-y-3">
                            <div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b ed-rule">
                                <div>
                                    <span class="text-xs font-bold">${esc(f.fileName)} (${esc(f.sheetName)})</span>
                                    <span class="text-[11px] ml-2" style="color:var(--text-secondary);">${f.rows.length} rows</span>
                                </div>
                                <div class="flex items-center gap-2 text-xs">
                                    <label class="font-semibold">Import As:</label>
                                    <select onchange="SmartStockMigration.setEntityType(${fIdx}, this.value)" class="ed-input py-1 px-2 text-xs">
                                        ${['products', 'sales', 'inventory_snapshot', 'purchases', 'suppliers', 'customers', 'movements'].map(et => `
                                            <option value="${et}" ${f.entityType === et ? 'selected' : ''}>${et.replace('_', ' ').toUpperCase()}</option>
                                        `).join('')}
                                    </select>
                                </div>
                            </div>
                            <div class="overflow-x-auto max-h-64">
                                <table class="w-full text-left text-xs border-collapse">
                                    <thead>
                                        <tr class="border-b ed-rule ed-kicker text-[10px]">
                                            <th class="py-1.5 pr-3">File Column</th>
                                            <th class="py-1.5 pr-3">SmartStock Field</th>
                                            <th class="py-1.5 pr-3">Confidence</th>
                                            <th class="py-1.5">Sample Values</th>
                                        </tr>
                                    </thead>
                                    <tbody class="divide-y" style="border-color:var(--border-hairline);">
                                        ${(f.analysis?.columns || []).map(col => {
                                            const curMap = f.mappings[col.original_column] || '';
                                            const confPct = Math.round((col.confidence || 0) * 100);
                                            return `
                                                <tr>
                                                    <td class="py-2 pr-3 font-semibold">${esc(col.original_column)}</td>
                                                    <td class="py-2 pr-3">
                                                        <select data-file-idx="${fIdx}" data-col-name="${esc(col.original_column)}" class="mig-col-map-select ed-input py-1 px-2 text-xs w-full max-w-[210px]">
                                                            ${ALL_CANONICAL_FIELDS.map(cf => `<option value="${cf.value}" ${curMap === cf.value ? 'selected' : ''}>${cf.label}</option>`).join('')}
                                                        </select>
                                                    </td>
                                                    <td class="py-2 pr-3 font-tabular">${confPct > 0 ? `${confPct}%` : 'Manual'}</td>
                                                    <td class="py-2 truncate max-w-[200px]" style="color:var(--text-secondary);">${esc((col.sample_values || []).join(', '))}</td>
                                                </tr>
                                            `;
                                        }).join('')}
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    `).join('')}

                    <div class="pt-2 border-t ed-rule flex items-center justify-between">
                        <button type="button" onclick="SmartStockMigration.setStep(1)" class="ed-btn-secondary text-xs">← Back</button>
                        <button type="button" onclick="SmartStockMigration.runValidation()" class="ed-btn-primary text-xs">Validate &amp; Reconcile →</button>
                    </div>
                </div>
            `;
        } else if (migrationState.step === 3 && migrationState.validation) {
            const v = migrationState.validation;
            const c = v.counts || {};
            const r = v.reconciliation || {};
            const previewRows = (v.valid_records || []).slice(0, 6);
            bodyHtml = `
                <div class="space-y-4">
                    <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
                        <div class="ed-well p-3"><span class="ed-kicker block">Valid Ready</span><strong class="font-tabular text-xl" style="color:var(--status-success);">${c.valid || 0}</strong></div>
                        <div class="ed-well p-3"><span class="ed-kicker block">Needs Review</span><strong class="font-tabular text-xl" style="color:var(--status-warning);">${c.needs_review || 0}</strong></div>
                        <div class="ed-well p-3"><span class="ed-kicker block">Duplicates Skipped</span><strong class="font-tabular text-xl" style="color:var(--text-secondary);">${c.duplicates || 0}</strong></div>
                        <div class="ed-well p-3"><span class="ed-kicker block">Invalid Rows</span><strong class="font-tabular text-xl" style="color:var(--status-danger);">${c.invalid || 0}</strong></div>
                    </div>

                    <div class="ed-sheet p-4 space-y-2 text-xs">
                        <div class="font-bold">Historical Data Reconciliation Report</div>
                        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2" style="color:var(--text-secondary);">
                            <div>Date Coverage: <strong>${esc(r.date_coverage?.start_date || 'N/A')} → ${esc(r.date_coverage?.end_date || 'N/A')}</strong></div>
                            <div>Historical Revenue: <strong>${window.SmartStock ? SmartStock.formatINR(r.total_historical_revenue || 0) : r.total_historical_revenue}</strong></div>
                            <div>Units Sold: <strong>${r.total_units_sold || 0} units</strong></div>
                        </div>
                        ${(r.unmatched_sales_skus && r.unmatched_sales_skus.length > 0) ? `
                            <div class="text-[11px]" style="color:var(--status-warning);">Unmatched sales SKUs (will auto-create catalog records if committed): ${esc(r.unmatched_sales_skus.slice(0, 8).join(', '))}</div>
                        ` : ''}
                        ${(v.invalid_records && v.invalid_records.length > 0) ? `
                            <div class="pt-1">
                                <button type="button" onclick="SmartStockMigration.downloadErrorReport()" class="text-xs font-semibold underline" style="color:var(--status-danger);">Download Invalid Rows Report (${v.invalid_records.length})</button>
                            </div>
                        ` : ''}
                    </div>

                    ${previewRows.length > 0 ? `
                        <div class="ed-well p-3 text-xs space-y-1.5">
                            <div class="font-semibold">Sample Transformed Records (${previewRows.length} shown)</div>
                            <div class="overflow-x-auto">
                                <table class="w-full text-left text-[11px]">
                                    <thead><tr class="border-b ed-rule"><th class="py-1 pr-2">Entity</th><th class="py-1 pr-2">SKU</th><th class="py-1 pr-2">Name</th><th class="py-1 pr-2">Price/Amt</th><th class="py-1">Qty/Stock</th></tr></thead>
                                    <tbody>
                                        ${previewRows.map(pr => `<tr><td class="py-1 pr-2">${esc(pr.entity)}</td><td class="py-1 pr-2 font-tabular">${esc(pr.sku)}</td><td class="py-1 pr-2">${esc(pr.name || pr.product_name || pr.supplier || '')}</td><td class="py-1 pr-2 font-tabular">${esc(pr.unit_price ?? pr.sale_amount ?? pr.total_amount ?? '—')}</td><td class="py-1 font-tabular">${esc(pr.stock_on_hand ?? pr.units ?? '—')}</td></tr>`).join('')}
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    ` : ''}

                    <div class="pt-2 border-t ed-rule flex items-center justify-between">
                        <button type="button" onclick="SmartStockMigration.setStep(2)" class="ed-btn-secondary text-xs">← Adjust Mappings</button>
                        <button type="button" onclick="SmartStockMigration.commitImport()" class="ed-btn-primary text-xs">Confirm &amp; Commit Migration →</button>
                    </div>
                </div>
            `;
        } else if (migrationState.step === 4 && migrationState.commitResult) {
            const res = migrationState.commitResult;
            const s = res.summary || {};
            const pm = res.post_migration || {};
            bodyHtml = `
                <div class="space-y-4">
                    <div class="ed-well p-4 flex items-center gap-3" style="border-left:4px solid var(--status-success);">
                        <span class="material-symbols-outlined text-[28px]" style="color:var(--status-success);">verified</span>
                        <div>
                            <h4 class="font-editorial text-lg font-semibold">BUSINESS DATA MIGRATION COMPLETED</h4>
                            <p class="text-xs" style="color:var(--text-secondary);">Batch ID: <code>${esc(res.batch_id)}</code> • AI Intelligence Initialized</p>
                        </div>
                    </div>

                    <div class="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs">
                        <div class="ed-well p-3">Products Imported/Updated: <strong class="block text-base font-tabular">${(s.products_imported || 0) + (s.products_updated || 0)}</strong></div>
                        <div class="ed-well p-3">Historical Sales Imported: <strong class="block text-base font-tabular">${s.sales_imported || 0}</strong></div>
                        <div class="ed-well p-3">Purchases Imported: <strong class="block text-base font-tabular">${s.purchases_imported || 0}</strong></div>
                        <div class="ed-well p-3">Suppliers / Customers: <strong class="block text-base font-tabular">${(s.suppliers_imported || 0)} / ${(s.customers_imported || 0)}</strong></div>
                        <div class="ed-well p-3">Duplicates Skipped: <strong class="block text-base font-tabular">${s.duplicates_skipped || 0}</strong></div>
                        <div class="ed-well p-3">Forecast-Ready SKUs: <strong class="block text-base font-tabular">${pm.forecast_ready_skus || 0}</strong></div>
                    </div>

                    <div class="ed-sheet p-3.5 text-xs space-y-1" style="color:var(--text-secondary);">
                        <div><strong>Coverage:</strong> ${esc(pm.historical_coverage?.start || '—')} → ${esc(pm.historical_coverage?.end || '—')}</div>
                        <div><strong>Total Historical Revenue:</strong> ${window.SmartStock ? SmartStock.formatINR(pm.total_historical_revenue || 0) : pm.total_historical_revenue} • <strong>Inventory Valuation:</strong> ${window.SmartStock ? SmartStock.formatINR(pm.inventory_valuation || 0) : pm.inventory_valuation}</div>
                        <div><strong>Anomalies Detected &amp; Persisted:</strong> ${pm.anomalies_detected || 0}</div>
                    </div>

                    <div class="pt-2 border-t ed-rule flex items-center justify-between">
                        <button type="button" id="mig-rollback-btn" data-batch-id="${esc(res.batch_id)}" class="ed-btn-secondary text-xs" style="color:var(--status-danger);">Rollback This Import</button>
                        <button type="button" onclick="SmartStockMigration.finishAndReload()" class="ed-btn-primary text-xs">Done &amp; Refresh Store</button>
                    </div>
                </div>
            `;
        }

        dialog.innerHTML = `
            <div class="p-4 border-b ed-rule flex items-center justify-between shrink-0" style="background:var(--bg-subtle);">
                <div>
                    <h3 class="font-editorial text-lg font-semibold">Business Data Import &amp; Migration Center</h3>
                    <div class="flex flex-wrap gap-1.5 mt-1.5">${stepperHtml}</div>
                </div>
                <button type="button" onclick="SmartStockMigration.close()" class="w-10 h-10 rounded-lg flex items-center justify-center cursor-pointer" style="color:var(--text-secondary);">
                    <span class="material-symbols-outlined text-[20px]">close</span>
                </button>
            </div>
            <div class="p-4 sm:p-5 overflow-y-auto flex-1">${bodyHtml}</div>
        `;

        // Attach safe DOM event listeners (avoids inline HTML attribute entity-decoding XSS)
        dialog.querySelectorAll('.mig-col-map-select').forEach(sel => {
            sel.addEventListener('change', (e) => {
                const fIdx = parseInt(sel.getAttribute('data-file-idx'), 10);
                const colName = sel.getAttribute('data-col-name') || '';
                SmartStockMigration.setColumnMapping(fIdx, colName, e.target.value);
            });
        });
        const rbBtn = dialog.querySelector('#mig-rollback-btn');
        if (rbBtn) {
            rbBtn.addEventListener('click', () => {
                const bid = rbBtn.getAttribute('data-batch-id');
                if (bid) SmartStockMigration.rollbackBatch(bid);
            });
        }
    }

    const SmartStockMigration = {
        open() {
            const modal = ensureMigrationModal();
            migrationState = { step: 1, mode: 'initial_migration', files: [], validation: null, commitResult: null };
            renderMigrationModal();
            modal.classList.remove('hidden');
            modal.classList.add('flex');
        },
        close() {
            const modal = document.getElementById('migration-center-modal');
            if (modal) {
                modal.classList.add('hidden');
                modal.classList.remove('flex');
            }
        },
        setStep(step) {
            migrationState.step = step;
            renderMigrationModal();
        },
        setMode(mode) {
            migrationState.mode = mode;
            renderMigrationModal();
        },
        removeFile(idx) {
            migrationState.files.splice(idx, 1);
            renderMigrationModal();
        },
        async handleFilesSelected(fileList) {
            if (!fileList || fileList.length === 0) return;
            for (const file of Array.from(fileList)) {
                try {
                    const sheets = await parseUploadedFile(file);
                    sheets.forEach(s => {
                        migrationState.files.push({
                            fileName: s.fileName,
                            sheetName: s.sheetName,
                            headers: s.headers,
                            rows: s.rows,
                            analysis: null,
                            entityType: 'products',
                            mappings: {}
                        });
                    });
                } catch (err) {
                    if (window.SmartStock) SmartStock.showToast(err.message || 'Could not parse file', 'error');
                }
            }
            renderMigrationModal();
        },
        async goToMapping() {
            const base = getApiBase();
            for (const f of migrationState.files) {
                try {
                    const resp = await fetch(`${base}/api/v1/user/import/analyze`, {
                        method: 'POST',
                        headers: getHeaders({ 'Content-Type': 'application/json' }),
                        body: JSON.stringify({
                            file_name: f.fileName,
                            headers: f.headers,
                            sample_rows: f.rows.slice(0, 5)
                        })
                    });
                    if (resp.ok) {
                        const data = await resp.json();
                        f.analysis = data;
                        f.entityType = data.detected_entity_type || 'products';
                        f.mappings = {};
                        (data.columns || []).forEach(c => {
                            if (c.suggested_field) f.mappings[c.original_column] = c.suggested_field;
                        });
                    }
                } catch (e) {
                    if (window.SmartStock) SmartStock.showToast('Column analysis failed for ' + f.fileName, 'error');
                }
            }
            migrationState.step = 2;
            renderMigrationModal();
        },
        setEntityType(fileIdx, val) {
            if (migrationState.files[fileIdx]) {
                migrationState.files[fileIdx].entityType = val;
            }
        },
        setColumnMapping(fileIdx, origCol, targetField) {
            if (migrationState.files[fileIdx]) {
                migrationState.files[fileIdx].mappings[origCol] = targetField;
            }
        },
        async runValidation() {
            const base = getApiBase();
            const datasets = migrationState.files.map(f => ({
                file_name: f.fileName,
                sheet_name: f.sheetName,
                entity_type: f.entityType,
                mappings: f.mappings,
                rows: f.rows
            }));
            const resp = await fetch(`${base}/api/v1/user/import/validate`, {
                method: 'POST',
                headers: getHeaders({ 'Content-Type': 'application/json' }),
                body: JSON.stringify({ mode: migrationState.mode, datasets })
            });
            if (!resp.ok) {
                if (window.SmartStock) SmartStock.showToast('Validation failed on server', 'error');
                return;
            }
            migrationState.validation = await resp.json();
            migrationState.step = 3;
            renderMigrationModal();
        },
        downloadErrorReport() {
            const errs = migrationState.validation?.invalid_records || [];
            if (errs.length === 0) return;
            const csvCell = (v) => `"${neutralizeFormula(v).replace(/"/g, '""')}"`;
            const lines = ['file,row,entity,sku,reason'];
            errs.forEach(e => {
                lines.push([csvCell(e.file), csvCell(e.row), csvCell(e.entity), csvCell(e.sku), csvCell(e.reason)].join(','));
            });
            const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = 'smartstock_import_errors.csv';
            a.click();
        },
        async commitImport() {
            const v = migrationState.validation;
            if (!v) return;
            const allToCommit = (v.valid_records || []).concat(v.review_records || []);
            if (allToCommit.length === 0) {
                if (window.SmartStock) SmartStock.showToast('No valid records to commit', 'error');
                return;
            }
            const base = getApiBase();
            const resp = await fetch(`${base}/api/v1/user/import/commit`, {
                method: 'POST',
                headers: getHeaders({ 'Content-Type': 'application/json' }),
                body: JSON.stringify({
                    mode: migrationState.mode,
                    file_names: migrationState.files.map(f => f.fileName),
                    validation_counts: v.counts || {},
                    records: allToCommit
                })
            });
            if (!resp.ok) {
                const err = await resp.json().catch(() => ({}));
                if (window.SmartStock) SmartStock.showToast(err.detail || 'Migration commit failed', 'error');
                return;
            }
            migrationState.commitResult = await resp.json();
            migrationState.step = 4;
            if (window.SmartStock) {
                await SmartStock.syncSalesFromBackend();
                await SmartStock.getProducts();
            }
            renderMigrationModal();
        },
        async rollbackBatch(batchId) {
            const base = getApiBase();
            const resp = await fetch(`${base}/api/v1/user/import/${encodeURIComponent(batchId)}/rollback`, {
                method: 'POST',
                headers: getHeaders()
            });
            if (resp.ok) {
                if (window.SmartStock) SmartStock.showToast('Import batch rolled back safely.', 'info');
                this.finishAndReload();
            }
        },
        async finishAndReload() {
            this.close();
            if (window.SmartStock) {
                await SmartStock.syncSalesFromBackend();
                await SmartStock.bindLivePageData();
            }
        },
        downloadSampleTemplate,
        openExportModal() {
            let modal = document.getElementById('export-center-modal');
            if (!modal) {
                modal = document.createElement('div');
                modal.id = 'export-center-modal';
                modal.className = 'fixed inset-0 bg-black/60 z-[75] hidden items-center justify-center p-4';
                modal.innerHTML = `
                    <div class="w-full max-w-lg rounded-2xl shadow-2xl border ed-rule overflow-hidden flex flex-col" style="background:var(--bg-surface); color:var(--text-primary);">
                        <div class="p-4 border-b ed-rule flex items-center justify-between" style="background:var(--bg-subtle);">
                            <h3 class="font-editorial text-lg font-semibold">SmartStock Data Export Center</h3>
                            <button type="button" onclick="SmartStockMigration.closeExportModal()" class="w-9 h-9 rounded-lg flex items-center justify-center cursor-pointer"><span class="material-symbols-outlined text-[20px]">close</span></button>
                        </div>
                        <div class="p-5 space-y-3 text-xs">
                            <div>
                                <label class="block font-semibold mb-1">Dataset to Export (Complete Tenant Data)</label>
                                <select id="exp-dataset" class="ed-input w-full h-10">
                                    <option value="products">Product Catalogue</option>
                                    <option value="inventory">Current Inventory</option>
                                    <option value="sales">Complete Sales History</option>
                                    <option value="purchases">Purchase History</option>
                                    <option value="suppliers">Suppliers Directory</option>
                                    <option value="customers">Customers Directory</option>
                                    <option value="movements">Inventory Movements Ledger</option>
                                    <option value="anomalies">Anomaly Reports</option>
                                    <option value="forecasts">Forecast Results (14D)</option>
                                    <option value="backup">Complete Business Backup (JSON + Manifest)</option>
                                </select>
                            </div>
                            <div class="grid grid-cols-2 gap-3">
                                <div>
                                    <label class="block font-semibold mb-1">Format</label>
                                    <select id="exp-format" class="ed-input w-full h-10">
                                        <option value="csv">CSV (.csv)</option>
                                        <option value="xlsx">Excel Workbook (.xlsx)</option>
                                        <option value="json">JSON (.json)</option>
                                    </select>
                                </div>
                                <div>
                                    <label class="block font-semibold mb-1">Filter by SKU (Optional)</label>
                                    <input id="exp-sku" type="text" placeholder="e.g. SKU-001" class="ed-input w-full h-10" />
                                </div>
                            </div>
                            <div class="grid grid-cols-2 gap-3">
                                <div>
                                    <label class="block font-semibold mb-1">Start Date</label>
                                    <input id="exp-start" type="date" class="ed-input w-full h-10" />
                                </div>
                                <div>
                                    <label class="block font-semibold mb-1">End Date</label>
                                    <input id="exp-end" type="date" class="ed-input w-full h-10" />
                                </div>
                            </div>
                            <div class="pt-3 flex justify-end gap-2 border-t ed-rule">
                                <button type="button" onclick="SmartStockMigration.closeExportModal()" class="ed-btn-secondary">Cancel</button>
                                <button type="button" onclick="SmartStockMigration.runExport()" class="ed-btn-primary">Download Export</button>
                            </div>
                        </div>
                    </div>
                `;
                document.body.appendChild(modal);
            }
            modal.classList.remove('hidden');
            modal.classList.add('flex');
        },
        closeExportModal() {
            const modal = document.getElementById('export-center-modal');
            if (modal) {
                modal.classList.add('hidden');
                modal.classList.remove('flex');
            }
        },
        async runExport() {
            const ds = document.getElementById('exp-dataset')?.value || 'products';
            const fmt = document.getElementById('exp-format')?.value || 'csv';
            const sku = document.getElementById('exp-sku')?.value?.trim() || '';
            const start = document.getElementById('exp-start')?.value || '';
            const end = document.getElementById('exp-end')?.value || '';
            const base = getApiBase();
            const q = new URLSearchParams({ format: (fmt === 'xlsx' || ds === 'backup') ? 'json' : fmt });
            if (sku) q.set('sku', sku);
            if (start) q.set('start_date', start);
            if (end) q.set('end_date', end);

            const resp = await fetch(`${base}/api/v1/user/export/${ds}?${q.toString()}`, { headers: getHeaders() });
            if (!resp.ok) {
                if (window.SmartStock) SmartStock.showToast('Export failed on server', 'error');
                return;
            }
            if (fmt === 'xlsx' && ds !== 'backup') {
                await ensureSheetJS();
                const data = await resp.json();
                if (window.XLSX && data.rows) {
                    const safeRows = data.rows.map(row => {
                        const out = {};
                        Object.keys(row).forEach(k => {
                            const v = row[k];
                            out[k] = typeof v === 'string' ? neutralizeFormula(v) : v;
                        });
                        return out;
                    });
                    const ws = window.XLSX.utils.json_to_sheet(safeRows);
                    const wb = window.XLSX.utils.book_new();
                    window.XLSX.utils.book_append_sheet(wb, ws, ds);
                    window.XLSX.writeFile(wb, `smartstock_${ds}.xlsx`);
                    this.closeExportModal();
                    return;
                }
            }
            const blob = await resp.blob();
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = ds === 'backup' ? 'smartstock_backup.json' : `smartstock_${ds}.${fmt === 'json' ? 'json' : 'csv'}`;
            a.click();
            this.closeExportModal();
        }
    };

    window.SmartStockMigration = SmartStockMigration;

    // Wire SmartStock.openImportModal & export modal once SmartStock is loaded
    function attachHooks() {
        if (window.SmartStock) {
            window.SmartStock.openImportModal = () => SmartStockMigration.open();
            window.SmartStock.closeImportModal = () => SmartStockMigration.close();
            window.SmartStock.openExportModal = () => SmartStockMigration.openExportModal();
        }
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', attachHooks);
    } else {
        attachHooks();
    }
})(window);
