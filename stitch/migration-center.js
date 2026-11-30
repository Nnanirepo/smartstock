/**
 * SmartStock — Intelligent Business Data Import & Migration Center + Data Export Center
 * Supports multi-file CSV / XLSX / XLS uploads, AI-assisted column mapping, validation,
 * historical SKU reconciliation, 3 import modes, idempotent batch commits, rollback, and exports.
 */
(function (window) {
    let migrationState = {
        step: 1,
        mode: 'update_existing',
        files: [],        // { fileName, sheetName, headers, rows, analysis, entityType, mappings }
        validation: null, // response from /api/v1/user/import/validate
        commitResult: null,
        isProcessing: false,
        processingMessage: ''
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
            || (window.location && window.location.origin ? (window.location.port === '3000' ? `${window.location.protocol}//${window.location.hostname}:8000` : window.location.origin) : 'http://localhost:8000');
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

        // Auto-detect delimiter from first line (comma, semicolon, tab, pipe)
        let delimiter = ',';
        const firstLine = lines[0];
        let cComma = 0, cSemi = 0, cTab = 0, cPipe = 0;
        let inQ = false;
        for (let i = 0; i < firstLine.length; i++) {
            if (firstLine[i] === '"') inQ = !inQ;
            else if (!inQ) {
                if (firstLine[i] === ',') cComma++;
                else if (firstLine[i] === ';') cSemi++;
                else if (firstLine[i] === '\t') cTab++;
                else if (firstLine[i] === '|') cPipe++;
            }
        }
        if (cSemi > cComma && cSemi >= cTab && cSemi >= cPipe) delimiter = ';';
        else if (cTab > cComma && cTab > cSemi && cTab >= cPipe) delimiter = '\t';
        else if (cPipe > cComma && cPipe > cSemi && cPipe > cTab) delimiter = '|';

        const parseLine = (line) => {
            const res = [];
            let cur = '';
            let inQuotes = false;
            for (let i = 0; i < line.length; i++) {
                const ch = line[i];
                if (ch === '"') {
                    if (inQuotes && line[i + 1] === '"') {
                        cur += '"';
                        i++;
                    } else {
                        inQuotes = !inQuotes;
                    }
                } else if (ch === delimiter && !inQuotes) {
                    res.push(cur.trim());
                    cur = '';
                } else {
                    cur += ch;
                }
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

        const steps = ['Step 1: Upload CSV', 'Step 2: Preview', 'Step 3: Import Complete'];
        const stepperHtml = steps.map((lbl, idx) => {
            const active = migrationState.step === (idx + 1);
            const done = migrationState.step > (idx + 1);
            return `<div class="px-3 py-1 rounded-full text-xs font-semibold ${active ? 'bg-primary text-on-primary' : (done ? 'ed-badge-success' : 'ed-well')}" style="${!active && !done ? 'color:var(--text-secondary);' : ''}">${lbl}</div>`;
        }).join('');

        let bodyHtml = '';

        if (migrationState.isProcessing) {
            bodyHtml = `
                <div class="py-12 flex flex-col items-center justify-center space-y-4 text-center">
                    <span class="material-symbols-outlined text-[44px] animate-spin text-primary">progress_activity</span>
                    <div>
                        <h4 class="font-editorial text-lg font-semibold text-on-surface">${esc(migrationState.processingMessage || 'Processing spreadsheet...')}</h4>
                        <p class="text-xs text-on-surface-variant mt-1">Analyzing columns, validating numbers, and preparing live preview...</p>
                    </div>
                </div>
            `;
        } else if (migrationState.step === 1) {
            bodyHtml = `
                <div class="space-y-4">
                    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-xl ed-well text-xs">
                        <div>
                            <span class="font-semibold block text-on-surface">Import Mode</span>
                            <span class="text-on-surface-variant text-[11px]">How should products matching an existing SKU be handled?</span>
                        </div>
                        <div class="flex items-center gap-1.5 shrink-0">
                            <button type="button" onclick="SmartStockMigration.setMode('update_existing')"
                                class="px-2.5 py-1.5 rounded-lg border text-xs font-semibold cursor-pointer transition-all ${migrationState.mode === 'update_existing' ? 'bg-primary text-on-primary border-primary' : 'bg-surface-container border-outline/20 text-on-surface-variant'}">
                                Update &amp; Add Products
                            </button>
                            <button type="button" onclick="SmartStockMigration.setMode('add_new')"
                                class="px-2.5 py-1.5 rounded-lg border text-xs font-semibold cursor-pointer transition-all ${migrationState.mode === 'add_new' ? 'bg-primary text-on-primary border-primary' : 'bg-surface-container border-outline/20 text-on-surface-variant'}">
                                Add Only New
                            </button>
                        </div>
                    </div>

                    <div class="border-2 border-dashed border-outline/20 hover:border-primary rounded-2xl p-8 text-center cursor-pointer transition-colors bg-surface-container-low"
                         onclick="document.getElementById('mig-file-input').click()">
                        <div class="w-12 h-12 rounded-2xl bg-primary/10 text-primary flex items-center justify-center mx-auto mb-2">
                            <span class="material-symbols-outlined text-[28px]">upload_file</span>
                        </div>
                        <h4 class="font-bold text-base text-on-surface">Select or Drop CSV File</h4>
                        <p class="text-xs text-on-surface-variant mt-1 max-w-md mx-auto">
                            Upload your product catalogue, stock inventory, or sales history. Columns like Name, SKU, Price, Cost, and Stock are mapped automatically.
                        </p>
                        <input id="mig-file-input" type="file" accept=".csv,text/csv,.xlsx,.xls" class="hidden" onchange="SmartStockMigration.handleFilesSelected(this.files)" />
                    </div>

                    <div class="pt-2 border-t border-outline/10 flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div class="flex flex-wrap items-center gap-2">
                            <span class="text-on-surface-variant">Download Sample Templates:</span>
                            <button type="button" onclick="SmartStockMigration.downloadSampleTemplate('products')" class="font-semibold text-primary hover:underline">Product Catalogue CSV</button>
                            <span class="text-outline">•</span>
                            <button type="button" onclick="SmartStockMigration.downloadSampleTemplate('sales')" class="font-semibold text-primary hover:underline">Historical Sales CSV</button>
                        </div>
                    </div>
                </div>
            `;
        } else if (migrationState.step === 2 && migrationState.validation) {
            const v = migrationState.validation;
            const c = v.counts || {};
            const r = v.reconciliation || {};
            const previewRows = (v.valid_records || []).slice(0, 5);
            const totalRows = (c.valid || 0) + (c.duplicates || 0) + (c.invalid || 0) + (c.needs_review || 0);
            const isSales = (v.valid_records || []).some(rec => rec.entity === 'sales');

            bodyHtml = `
                <div class="space-y-4">
                    <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-center">
                        <div class="p-3 rounded-xl ed-well">
                            <span class="text-[10px] font-semibold uppercase tracking-wider block text-on-surface-variant">Total Rows</span>
                            <strong class="font-tabular text-xl text-on-surface">${totalRows}</strong>
                        </div>
                        <div class="p-3 rounded-xl ed-well">
                            <span class="text-[10px] font-semibold uppercase tracking-wider block text-on-surface-variant">${isSales ? 'Sales Detected' : 'Ready to Import'}</span>
                            <strong class="font-tabular text-xl" style="color:var(--status-success);">${c.valid || 0}</strong>
                        </div>
                        <div class="p-3 rounded-xl ed-well">
                            <span class="text-[10px] font-semibold uppercase tracking-wider block text-on-surface-variant">Duplicate / Existing</span>
                            <strong class="font-tabular text-xl text-on-surface-variant">${c.duplicates || 0}</strong>
                        </div>
                        <div class="p-3 rounded-xl ed-well">
                            <span class="text-[10px] font-semibold uppercase tracking-wider block text-on-surface-variant">Skipped Rows</span>
                            <strong class="font-tabular text-xl ${c.invalid > 0 ? 'text-red-500' : 'text-on-surface-variant'}">${c.invalid || 0}</strong>
                        </div>
                    </div>

                    ${(v.invalid_records && v.invalid_records.length > 0) ? `
                        <div class="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-500 space-y-1">
                            <div class="font-semibold flex items-center gap-1.5">
                                <span class="material-symbols-outlined text-[16px]">info</span>
                                <span>${v.invalid_records.length} row(s) skipped due to missing or invalid data:</span>
                            </div>
                            <div class="text-[11px] max-h-24 overflow-y-auto space-y-0.5 pl-5">
                                ${v.invalid_records.slice(0, 5).map(ir => `<div>Row ${ir.row}: ${esc(ir.reason)}</div>`).join('')}
                                ${v.invalid_records.length > 5 ? `<div>...and ${v.invalid_records.length - 5} more skipped rows.</div>` : ''}
                            </div>
                        </div>
                    ` : ''}

                    ${previewRows.length > 0 ? `
                        <div class="ed-sheet p-3 space-y-2">
                            <div class="flex items-center justify-between text-xs">
                                <span class="font-bold text-on-surface">Data Preview (First ${previewRows.length} Records)</span>
                                <span class="text-on-surface-variant text-[11px]">${isSales ? 'Sales Ledger' : 'Inventory Catalogue'}</span>
                            </div>
                            <div class="overflow-x-auto">
                                <table class="w-full text-left text-xs border-collapse">
                                    <thead>
                                        <tr class="border-b ed-rule text-[10px] uppercase font-semibold text-on-surface-variant">
                                            <th class="py-2 pr-3">SKU</th>
                                            <th class="py-2 pr-3">Product Name</th>
                                            <th class="py-2 pr-3 text-right">Selling Price</th>
                                            <th class="py-2 pr-3 text-right">Cost Price</th>
                                            <th class="py-2 pr-3 text-right">${isSales ? 'Units Sold' : 'Stock'}</th>
                                            <th class="py-2">Category</th>
                                        </tr>
                                    </thead>
                                    <tbody class="divide-y divide-outline/10 text-[11px]">
                                        ${previewRows.map(pr => {
                                            const pName = pr.name || pr.product_name || '—';
                                            const pPrice = pr.unit_price ?? pr.sale_amount ?? 0;
                                            const pCost = pr.unit_cost !== null && pr.unit_cost !== undefined ? pr.unit_cost : '—';
                                            const pStock = pr.stock_on_hand ?? pr.units ?? 0;
                                            const pCat = pr.category_name || pr.category || 'Groceries & Grains';
                                            return `
                                                <tr>
                                                    <td class="py-2 pr-3 font-mono font-semibold">${esc(pr.sku || 'AUTO')}</td>
                                                    <td class="py-2 pr-3 font-medium text-on-surface">${esc(pName)}</td>
                                                    <td class="py-2 pr-3 text-right font-mono">${window.SmartStock ? SmartStock.formatINR(pPrice) : '₹' + pPrice}</td>
                                                    <td class="py-2 pr-3 text-right font-mono text-on-surface-variant">${pCost !== '—' && window.SmartStock ? SmartStock.formatINR(pCost) : pCost}</td>
                                                    <td class="py-2 pr-3 text-right font-semibold">${pStock}</td>
                                                    <td class="py-2 text-on-surface-variant">${esc(pCat)}</td>
                                                </tr>
                                            `;
                                        }).join('')}
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    ` : `
                        <div class="p-6 text-center text-xs text-on-surface-variant ed-sheet">
                            No valid preview records found. Please check your CSV file format.
                        </div>
                    `}

                    <div class="pt-3 border-t border-outline/10 flex items-center justify-between gap-3">
                        <button type="button" onclick="SmartStockMigration.setStep(1)" class="px-4 py-2 rounded-xl ed-btn-secondary text-xs cursor-pointer">
                            ← Upload Different File
                        </button>
                        <button type="button" id="mig-commit-btn" onclick="SmartStockMigration.commitImport()"
                            ${(c.valid || 0) === 0 ? 'disabled' : ''}
                            class="px-5 py-2.5 rounded-xl bg-primary text-on-primary font-bold text-xs shadow-md hover:opacity-90 active:scale-95 transition-all flex items-center gap-1.5 cursor-pointer ${(c.valid || 0) === 0 ? 'opacity-50 cursor-not-allowed' : ''}">
                            <span class="material-symbols-outlined text-[18px]">check_circle</span>
                            <span>Import Now (${c.valid || 0} Items)</span>
                        </button>
                    </div>
                </div>
            `;
        } else if (migrationState.step === 3 && migrationState.commitResult) {
            const res = migrationState.commitResult;
            const s = res.summary || {};
            const pm = res.post_migration || {};
            const totalProds = (s.products_imported || 0) + (s.products_updated || 0);

            bodyHtml = `
                <div class="space-y-4">
                    <div class="p-5 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 flex items-center gap-4">
                        <div class="w-12 h-12 rounded-xl bg-emerald-500/20 text-emerald-500 flex items-center justify-center shrink-0">
                            <span class="material-symbols-outlined text-[30px]">task_alt</span>
                        </div>
                        <div>
                            <h4 class="font-bold text-base text-on-surface">Import Complete &amp; Synchronized!</h4>
                            <p class="text-xs text-on-surface-variant mt-0.5">
                                All items are now saved to your cloud database and immediately available across Inventory and Point of Sale.
                            </p>
                        </div>
                    </div>

                    <div class="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs text-center">
                        <div class="p-3 rounded-xl ed-well">
                            <span class="text-[10px] font-semibold uppercase tracking-wider block text-on-surface-variant">Products Added / Updated</span>
                            <strong class="font-tabular text-xl text-primary">${totalProds}</strong>
                        </div>
                        <div class="p-3 rounded-xl ed-well">
                            <span class="text-[10px] font-semibold uppercase tracking-wider block text-on-surface-variant">Historical Sales Logged</span>
                            <strong class="font-tabular text-xl text-on-surface">${s.sales_imported || 0}</strong>
                        </div>
                        <div class="p-3 rounded-xl ed-well">
                            <span class="text-[10px] font-semibold uppercase tracking-wider block text-on-surface-variant">Duplicates Skipped</span>
                            <strong class="font-tabular text-xl text-on-surface-variant">${s.duplicates_skipped || 0}</strong>
                        </div>
                    </div>

                    <div class="pt-3 border-t border-outline/10 flex flex-wrap items-center justify-between gap-2">
                        <button type="button" id="mig-rollback-btn" data-batch-id="${esc(res.batch_id)}" class="text-xs text-red-500 font-medium hover:underline cursor-pointer">
                            Undo / Rollback Import
                        </button>
                        <div class="flex items-center gap-2">
                            <button type="button" onclick="window.location.href='07_sales.html'" class="px-4 py-2 rounded-xl ed-btn-secondary text-xs cursor-pointer">
                                Open POS Register
                            </button>
                            <button type="button" onclick="SmartStockMigration.finishAndReload()" class="px-5 py-2 rounded-xl bg-primary text-on-primary font-bold text-xs shadow-sm hover:opacity-90 cursor-pointer">
                                Done &amp; View Inventory
                            </button>
                        </div>
                    </div>
                </div>
            `;
        }

        dialog.innerHTML = `
            <div class="p-4 border-b ed-rule flex items-center justify-between shrink-0" style="background:var(--bg-subtle);">
                <div>
                    <h3 class="font-editorial text-lg font-semibold">Import Inventory &amp; Sales Data</h3>
                    <div class="flex flex-wrap gap-1.5 mt-1.5">${stepperHtml}</div>
                </div>
                <button type="button" onclick="SmartStockMigration.close()" class="w-10 h-10 rounded-lg flex items-center justify-center cursor-pointer" style="color:var(--text-secondary);">
                    <span class="material-symbols-outlined text-[20px]">close</span>
                </button>
            </div>
            <div class="p-4 sm:p-5 overflow-y-auto flex-1">${bodyHtml}</div>
        `;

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
            migrationState = {
                step: 1,
                mode: 'update_existing',
                files: [],
                validation: null,
                commitResult: null,
                isProcessing: false,
                processingMessage: ''
            };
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
            migrationState.files = [];
            migrationState.isProcessing = true;
            migrationState.processingMessage = 'Reading CSV file and analyzing columns...';
            renderMigrationModal();

            try {
                for (const file of Array.from(fileList)) {
                    const sheets = await parseUploadedFile(file);
                    sheets.forEach(s => {
                        const fileObj = {
                            fileName: s.fileName,
                            sheetName: s.sheetName,
                            headers: s.headers,
                            rows: s.rows,
                            analysis: null,
                            entityType: 'products',
                            mappings: {}
                        };
                        const hNorm = s.headers.map(h => (h || '').toLowerCase().replace(/[^a-z0-9]/g, ''));
                        if (hNorm.some(h => h.includes('saledate') || h.includes('sold') || h.includes('linetotal') || h.includes('saleid') || h.includes('billno'))) {
                            fileObj.entityType = 'sales';
                        } else if (hNorm.some(h => h.includes('ponumber') || h.includes('purchased'))) {
                            fileObj.entityType = 'purchases';
                        }
                        migrationState.files.push(fileObj);
                    });
                }

                if (migrationState.files.length === 0) {
                    migrationState.isProcessing = false;
                    renderMigrationModal();
                    return;
                }

                // Analyze and auto-map
                const base = getApiBase();
                for (const f of migrationState.files) {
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
                        f.entityType = data.detected_entity_type || f.entityType || 'products';
                        f.mappings = {};
                        (data.columns || []).forEach(c => {
                            if (c.suggested_field) f.mappings[c.original_column] = c.suggested_field;
                        });
                    }
                }

                // Automatically validate and prepare Preview
                migrationState.processingMessage = 'Validating records and preparing preview...';
                renderMigrationModal();

                const datasets = migrationState.files.map(f => ({
                    file_name: f.fileName,
                    sheet_name: f.sheetName,
                    entity_type: f.entityType,
                    mappings: f.mappings,
                    rows: f.rows
                }));

                const vResp = await fetch(`${base}/api/v1/user/import/validate`, {
                    method: 'POST',
                    headers: getHeaders({ 'Content-Type': 'application/json' }),
                    body: JSON.stringify({ mode: migrationState.mode, datasets })
                });

                if (vResp.ok) {
                    migrationState.validation = await vResp.json();
                    migrationState.step = 2; // Step 2: Preview
                } else {
                    const err = await vResp.json().catch(() => ({}));
                    if (window.SmartStock) SmartStock.showToast(err.detail || 'Validation failed', 'error');
                }
            } catch (err) {
                console.error('File parsing error:', err);
                if (window.SmartStock) SmartStock.showToast(err.message || 'Could not parse CSV file', 'error');
            } finally {
                migrationState.isProcessing = false;
                renderMigrationModal();
            }
        },
        async commitImport() {
            const v = migrationState.validation;
            if (!v) return;
            const allToCommit = (v.valid_records || []).concat(v.review_records || []);
            if (allToCommit.length === 0) {
                if (window.SmartStock) SmartStock.showToast('No valid records to import', 'error');
                return;
            }

            const btn = document.getElementById('mig-commit-btn');
            if (btn) {
                btn.disabled = true;
                btn.innerHTML = '<span class="material-symbols-outlined text-[16px] animate-spin inline-block align-middle mr-1">progress_activity</span> Importing...';
            }

            const base = getApiBase();
            try {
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
                    throw new Error(err.detail || 'Import commit failed on server');
                }

                migrationState.commitResult = await resp.json();
                migrationState.step = 3; // Step 3: Complete

                if (window.SmartStock) {
                    // Invalidate caches so Supabase and local UI are updated immediately
                    SmartStock._cachedProducts = null;
                    window.SmartStockCatalogCache = null;
                    await SmartStock.syncSalesFromBackend();
                    await SmartStock.getProducts();
                    await SmartStock.bindLivePageData();
                }
                renderMigrationModal();
            } catch (err) {
                console.error('Import error:', err);
                if (window.SmartStock) SmartStock.showToast(err.message || 'Import failed', 'error');
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = 'Import Now';
                }
            }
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
                SmartStock._cachedProducts = null;
                window.SmartStockCatalogCache = null;
                SmartStock.currentInventoryFilter = 'all';
                SmartStock.currentCategoryFilter = 'all';
                try { localStorage.setItem('smartstock_inventory_filter', 'all'); } catch (e) {}
                await SmartStock.syncSalesFromBackend();
                const fresh = await SmartStock.getProducts();
                await SmartStock.bindLivePageData();
                document.dispatchEvent(new CustomEvent('smartstock:catalog-updated', { detail: { products: fresh } }));
            }
            const currentScreen = (window.location && window.location.pathname) ? window.location.pathname.split('/').pop() : '';
            if (currentScreen !== '03_inventory.html') {
                window.location.href = '03_inventory.html';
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
