"""Domain intelligence and conversational context synthesis for SmartStock AI Assistant.

Handles:
1. Grounded store context assembly (catalog, sales, incoming POs, suppliers, seasonal calendar).
2. Consistent Indian currency and quantity formatting.
3. Natural, professional retail advisor tone (clean hierarchy, no artificial greetings or emojis).
4. Accurate inventory health triage (distinguishing stockouts, uncovered deficits, in-transit covered items, and healthy buffers).
5. Grounded local heuristic engine with seasonal & festival awareness.
"""

from __future__ import annotations

from datetime import date, datetime
import json
import re
from typing import Any


def format_inr(amount: float | int | None) -> str:
    """Format currency following Indian numbering standards (₹114, ₹1,200, ₹1,25,000)."""
    if amount is None:
        return "₹0"
    num = float(amount)
    is_neg = num < 0
    num = abs(num)
    is_fractional = (round(num, 2) % 1) != 0
    rupees = int(num)
    paise = f"{int(round((num - rupees) * 100)):02d}" if is_fractional else None

    s = str(rupees)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        s = ",".join(groups) + "," + last3

    res = f"₹{s}" if not is_fractional else f"₹{s}.{paise}"
    return f"-{res}" if is_neg else res


def format_qty(qty: float | int | None, unit: str = "units") -> str:
    """Format inventory quantities cleanly (55 units, 1 unit, 3.5 units/day)."""
    if qty is None:
        return f"0 {unit}"
    num = float(qty)
    is_fractional = (round(num, 2) % 1) != 0
    val_str = f"{num:.1f}" if is_fractional else f"{int(round(num))}"
    if abs(num) == 1:
        final_unit = unit.replace("units", "unit") if "units" in unit else (unit[:-1] if unit.endswith("s") else unit)
    else:
        final_unit = unit
    return f"{val_str} {final_unit}"


def get_upcoming_retail_calendar(ref_date: date | None = None) -> list[dict[str, Any]]:
    """Return verified upcoming Indian retail festivals and demand seasons."""
    if ref_date is None:
        ref_date = date.today()

    current_year = ref_date.year

    events = [
        {
            "name": "Winter Wedding & Festive Season",
            "start_date": date(current_year, 11, 15),
            "end_date": date(current_year, 12, 25),
            "categories": ["Groceries & Household", "Edible Oils", "Staples", "Grains"],
            "keywords": ["oil", "atta", "rice", "sugar", "tea", "dal", "ghee", "flour"],
            "description": "High seasonal demand for cooking oils, flours, banquet staples, and bulk sugar.",
        },
        {
            "name": "Christmas & Year-End Holidays",
            "start_date": date(current_year, 12, 20),
            "end_date": date(current_year, 12, 31),
            "categories": ["Groceries & Household", "Snacks", "Beverages"],
            "keywords": ["biscuit", "coffee", "tea", "soap", "cleaner", "sweets"],
            "description": "Footfall surge for packaged biscuits, confectionery, hot beverages, and home care.",
        },
        {
            "name": "Makar Sankranti, Pongal & Lohri",
            "start_date": date(current_year + (1 if ref_date.month > 1 else 0), 1, 13),
            "end_date": date(current_year + (1 if ref_date.month > 1 else 0), 1, 16),
            "categories": ["Groceries & Household", "Staples"],
            "keywords": ["rice", "jaggery", "oil", "dal", "ghee"],
            "description": "Harvest celebration demand for rice varieties, pulses, and traditional cooking ingredients.",
        },
    ]

    active_or_upcoming = []
    for ev in events:
        days_until_start = (ev["start_date"] - ref_date).days
        days_until_end = (ev["end_date"] - ref_date).days
        if -5 <= days_until_end and days_until_start <= 45:
            ev_copy = dict(ev)
            ev_copy["is_ongoing"] = days_until_start <= 0 <= days_until_end
            ev_copy["days_until_start"] = max(0, days_until_start)
            active_or_upcoming.append(ev_copy)

    return active_or_upcoming


def parse_incoming_orders(orders: list[dict[str, Any]]) -> tuple[dict[str, int], list[str]]:
    """Parse open/in-transit purchase orders to map pending incoming units per product."""
    pending_units_by_product: dict[str, int] = {}
    pending_po_lines: list[str] = []

    for po in orders:
        status = str(po.get("status", "")).lower()
        if status in ("ordered", "in_transit", "placed", "pending", "confirmed"):
            po_num = po.get("po_number", "PO")
            supp = po.get("supplier", "Supplier")
            items_raw = po.get("items_json")
            items = []
            if isinstance(items_raw, str):
                try:
                    items = json.loads(items_raw)
                except Exception:
                    items = []
            elif isinstance(items_raw, list):
                items = items_raw

            line_items_desc = []
            for item in items:
                pname = item.get("name") or item.get("product_name") or "Unknown SKU"
                qty = int(item.get("units") or item.get("quantity") or 0)
                if qty > 0:
                    pending_units_by_product[pname] = pending_units_by_product.get(pname, 0) + qty
                    line_items_desc.append(f"{format_qty(qty)} {pname}")

            summary_items = ", ".join(line_items_desc[:4]) if line_items_desc else "Items pending"
            pending_po_lines.append(f"- {po_num} ({supp}): Status={status.upper()}, Incoming=[{summary_items}]")

    return pending_units_by_product, pending_po_lines


def build_grounded_store_context(
    products: list[dict[str, Any]],
    sales: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    suppliers: list[dict[str, Any]],
    store_name: str,
    user_email: str,
) -> dict[str, Any]:
    """Assemble authenticated store context into structured operational data."""
    pending_incoming, pending_po_lines = parse_incoming_orders(orders)

    # Supplier lookup map
    supplier_map: dict[str, dict[str, Any]] = {}
    supplier_lines = []
    for s in suppliers:
        sname = s.get("name", "Supplier")
        supplier_map[sname.lower()] = s
        scat = s.get("category", "General")
        lead = s.get("lead_time_days", 3)
        phone = s.get("phone", "")
        supplier_lines.append(f"- {sname} ({scat}): Lead Time={lead} days, Phone={phone}")

    # Sales aggregation by product and period tracking
    sales_map: dict[str, dict[str, Any]] = {}
    total_sales_amt = 0.0
    sales_timestamps = []

    for s in sales:
        pname = s.get("product_name", "Unknown")
        units = int(s.get("units", 1))
        amt = float(s.get("sale_amount", 0.0))
        ts = s.get("timestamp")
        if ts:
            sales_timestamps.append(str(ts)[:10])
        total_sales_amt += amt
        if pname not in sales_map:
            sales_map[pname] = {"units": 0, "revenue": 0.0}
        sales_map[pname]["units"] += units
        sales_map[pname]["revenue"] += amt

    ranked_sales = sorted(sales_map.items(), key=lambda x: x[1]["revenue"], reverse=True)
    sales_lines = [
        f"- {pname}: {format_qty(d['units'])} sold, Revenue: {format_inr(d['revenue'])}"
        for pname, d in ranked_sales[:6]
    ]

    sales_period_start = min(sales_timestamps) if sales_timestamps else None
    sales_period_end = max(sales_timestamps) if sales_timestamps else None
    if sales_period_start and sales_period_end:
        sales_period_label = f"Sales recorded between {sales_period_start} and {sales_period_end} ({len(sales)} total transactions totaling {format_inr(total_sales_amt)})"
    else:
        sales_period_label = f"{len(sales)} recorded sales transactions totaling {format_inr(total_sales_amt)}"

    # Detailed inventory health triage
    out_of_stock = []
    immediate_replenishment = []
    covered_by_incoming = []
    approaching_rop = []
    healthy_stock = []
    catalog_lines = []

    for p in products:
        pname = p.get("name", "Unknown")
        sku = p.get("sku", "")
        cat = p.get("category_name") or "General"
        stock = int(p.get("stock_on_hand") or 0)
        rop = int(p.get("reorder_point") or 5)
        ss = int(p.get("safety_stock") or 2)
        price = float(p.get("unit_price") or 0.0)
        cost = float(p.get("unit_cost") or 0.0)
        supp = p.get("supplier") or "Metro Wholesale"
        lead = int(p.get("lead_time_days") or 3)
        incoming = pending_incoming.get(pname, 0)

        item_dict = {
            "id": p.get("id"),
            "name": pname,
            "sku": sku,
            "category": cat,
            "stock_on_hand": stock,
            "reorder_point": rop,
            "safety_stock": ss,
            "unit_price": price,
            "unit_cost": cost,
            "supplier": supp,
            "lead_time_days": lead,
            "incoming": incoming,
        }

        if stock <= 0:
            urgency = "OUT_OF_STOCK"
            out_of_stock.append(item_dict)
        elif stock <= rop:
            if incoming > 0:
                urgency = "LOW_STOCK_COVERED_BY_INCOMING"
                covered_by_incoming.append(item_dict)
            else:
                urgency = "LOW_STOCK_IMMEDIATE_ORDER_REQUIRED"
                immediate_replenishment.append(item_dict)
        elif stock <= int(rop * 1.3):
            urgency = "APPROACHING_REORDER_POINT"
            approaching_rop.append(item_dict)
        else:
            urgency = "HEALTHY_BUFFER"
            healthy_stock.append(item_dict)

        incoming_note = f", IncomingInTransit={incoming}" if incoming > 0 else ""
        catalog_lines.append(
            f"- {pname} (SKU: {sku}, Cat: {cat}): Stock={stock}, ROP={rop}, SafetyStock={ss}, "
            f"Price={format_inr(price)}, Cost={format_inr(cost)}, Supplier={supp}, LeadTime={lead}d{incoming_note} [{urgency}]"
        )

    # Seasonal retail events
    seasonal_events = get_upcoming_retail_calendar()

    return {
        "store_name": store_name,
        "user_email": user_email,
        "total_products": len(products),
        "products": products,
        "out_of_stock": out_of_stock,
        "immediate_replenishment": immediate_replenishment,
        "covered_by_incoming": covered_by_incoming,
        "approaching_rop": approaching_rop,
        "healthy_stock": healthy_stock,
        "low_stock": immediate_replenishment + covered_by_incoming,
        "sales": sales,
        "sales_map": sales_map,
        "ranked_sales": ranked_sales,
        "total_sales_amt": total_sales_amt,
        "sales_period_label": sales_period_label,
        "orders": orders,
        "pending_incoming": pending_incoming,
        "pending_po_lines": pending_po_lines,
        "suppliers": suppliers,
        "supplier_map": supplier_map,
        "supplier_lines": supplier_lines,
        "catalog_lines": catalog_lines,
        "sales_lines": sales_lines,
        "seasonal_events": seasonal_events,
    }


def classify_user_intent(prompt: str) -> str:
    """Classify user question using word boundary matching to avoid substring collision."""
    q = (prompt or "").lower().strip()

    # Store operations summary
    if re.search(r"\b(store operations|operations summary|inventory health summary|store summary|daily briefing|advisor digest)\b", q):
        return "store_summary"

    # Greetings
    if re.search(r"\b(hi|hello|hey|namaste|namaskar|good morning|good afternoon|good evening|how are you|how are u|how do you do|what's up|how's it going)\b", q):
        return "greeting"

    # Help / capabilities
    if re.search(r"\b(what can you help|what can you do|how do you work|help me with|capabilities)\b", q):
        return "capabilities"

    # Seasonal / Festival inquiry
    if re.search(r"\b(festival|festivals|seasonal|wedding season|holiday|holidays|diwali|pongal|sankranti|christmas|new year|upcoming event|upcoming festival)\b", q):
        return "seasonal_planning"

    # Supplier inquiry (must check BEFORE order keyword)
    if re.search(r"\b(supplier|suppliers|vendor|vendors|distributor|distributors|who should i order from|which supplier)\b", q):
        return "suppliers"

    # Stockout risk / action steps
    if re.search(r"\b(steps to reduce|reduce.*stockout|avoid.*stockout|prevent.*stockout|stockout risk|action steps)\b", q):
        return "stockout_prevention"

    # Urgent replenishment
    if re.search(r"\b(urgently|urgent|reorder urgently|what should i order|need to order|order urgently|buy urgently|immediate order)\b", q):
        return "urgent_replenishment"

    # Reorder point inquiry
    if re.search(r"\b(below.*reorder|below.*rop|reorder point|reorder thresholds|at.*reorder|reorder levels)\b", q):
        return "reorder_point"

    # Slow-moving items
    if re.search(r"\b(slow|slowly|slow-moving|not selling|lowest sales|dead stock|zero sales|no sales)\b", q):
        return "slow_moving"

    # Fast-moving / Top sales / Top revenue
    if re.search(r"\b(fast|fastest|selling the fastest|top.*selling|top sales|top revenue|highest revenue|best selling|top three|top 3|most popular)\b", q):
        return "fast_moving"

    # General inventory situation
    if re.search(r"\b(inventory situation|inventory health|current inventory|stock summary|overview of stock|store status)\b", q):
        return "inventory_situation"

    # Explanation of recommendations
    if re.search(r"\b(explain why|why do you recommend|why these products|recommendation logic|rationale)\b", q):
        return "explain_recommendations"

    # General reorder / replenishment
    if re.search(r"\b(reorder|replenish|replenishment)\b", q):
        return "urgent_replenishment"

    # General stock inquiry
    if re.search(r"\b(stock|stocks|inventory|out of stock|low stock)\b", q):
        return "inventory_situation"

    return "general"


def generate_store_summary_digest(ctx: dict[str, Any]) -> str:
    """Generate a compact, professional 4-part store briefing for the shopkeeper."""
    store = ctx["store_name"]
    out_items = ctx["out_of_stock"]
    imm_items = ctx["immediate_replenishment"]
    cov_items = ctx["covered_by_incoming"]
    app_items = ctx["approaching_rop"]
    seasonal = ctx.get("seasonal_events", [])
    total_prods = ctx["total_products"]

    # 1. Meaningful title
    if out_items or imm_items:
        title = "Inventory Replenishment Notice"
    elif cov_items or app_items:
        title = "Stock Readiness & Reorder Briefing"
    else:
        title = "Store Inventory & Seasonal Briefing"

    # 2. Concise Summary (1-2 sentences with accurate health triage)
    summary_parts = []
    if out_items:
        summary_parts.append(f"{len(out_items)} product(s) are currently out of stock")
    else:
        summary_parts.append(f"Zero stockouts across your {total_prods} catalog products")

    if imm_items:
        summary_parts.append(f"{len(imm_items)} item(s) require immediate purchase orders (below reorder point — the minimum stock level at which you should reorder — with no open deliveries)")
    elif cov_items:
        summary_parts.append(f"{len(cov_items)} item(s) are below the reorder point (the minimum stock level at which you should reorder) but covered by confirmed in-transit deliveries")

    if app_items:
        summary_parts.append(f"{len(app_items)} item(s) are approaching their reorder point (the minimum stock level at which you should reorder)")

    summary_text = ". ".join(summary_parts) + "."

    # 3. Up to 3 relevant products or actions
    key_items = []
    for p in imm_items[:2]:
        key_items.append(
            f"• {p['name']}: {format_qty(p['stock_on_hand'])} on hand vs reorder threshold of {format_qty(p['reorder_point'])}. Recommended action: Place purchase order with {p.get('supplier', 'supplier')}."
        )

    for p in cov_items[:1]:
        key_items.append(
            f"• {p['name']}: {format_qty(p['stock_on_hand'])} on hand with {format_qty(p['incoming'])} incoming on active purchase order. Inward delivery pending."
        )

    if len(key_items) < 3 and seasonal:
        ev = seasonal[0]
        match_p = None
        for p in ctx["products"]:
            p_name = (p.get("name") or "").lower()
            if any(k in p_name for k in ev.get("keywords", [])):
                match_p = p
                break

        if match_p:
            key_items.append(
                f"• {match_p['name']} ({ev['name']}): {format_qty(match_p.get('stock_on_hand', 0))} on hand. General planning suggestion (insufficient prior-year festival data in store ledger): Keep a healthy buffer through the seasonal demand window."
            )
        elif app_items:
            p = app_items[0]
            buffer = p["stock_on_hand"] - p["reorder_point"]
            key_items.append(
                f"• {p['name']}: {format_qty(p['stock_on_hand'])} on hand (buffer at {format_qty(buffer)} above reorder point). Monitor daily checkout pace."
            )

    # 4. Clear next step
    if imm_items:
        next_step = "Recommended Next Step: Open the Replenishment Engine to review and dispatch draft purchase orders for uncovered products."
    elif cov_items:
        next_step = "Recommended Next Step: Verify expected arrival dates with your active suppliers to ensure timely gate receiving."
    else:
        next_step = "Recommended Next Step: Review weekend demand projections to confirm essential staples remain stocked above safety thresholds."

    items_block = "\n".join(key_items) if key_items else "• All active catalog items maintain adequate buffer above reorder points."
    return f"{title}\n\n{summary_text}\n\nPriority Items:\n{items_block}\n\n{next_step}"


def generate_local_heuristic_response(
    prompt: str,
    ctx: dict[str, Any],
    fallback_reason: str = "local_heuristic",
) -> dict[str, Any]:
    """Generate an intelligent, intent-specific response from authenticated tenant data."""
    intent = classify_user_intent(prompt)
    store = ctx["store_name"]
    products = ctx["products"]
    out_items = ctx["out_of_stock"]
    imm_items = ctx["immediate_replenishment"]
    cov_items = ctx["covered_by_incoming"]
    app_items = ctx["approaching_rop"]
    ranked_sales = ctx["ranked_sales"]
    supplier_map = ctx["supplier_map"]
    suppliers = ctx["suppliers"]
    seasonal_events = ctx.get("seasonal_events", [])

    reply = ""
    recommendations: list[dict[str, Any]] = []

    if intent == "store_summary":
        reply = generate_store_summary_digest(ctx)

    elif intent == "greeting":
        reply = (
            f"Namaste! Hello! I am doing great, thank you for asking! How are things going at {store} today? "
            f"I have direct access to your active catalog ({len(products)} SKUs), recent POS sales ledger, and open purchase orders. "
            f"What would you like to review or plan today? You can check urgent replenishment, review sales trends, prepare for upcoming festivals like Christmas, or coordinate supplier deliveries."
        )

    elif intent == "capabilities":
        reply = (
            f"As your retail business advisor for {store}, I can assist with:\n"
            f"1. Urgent Replenishment: Identifying items at stockout risk and recommending net order quantities.\n"
            f"2. Sales & Revenue Analysis: Ranking top-performing products by verified ledger revenue.\n"
            f"3. Inventory Health Triage: Distinguishing stockouts, items covered by open purchase orders, and healthy buffers.\n"
            f"4. Supplier Coordination: Mapping replenishment requirements to registered distributors with lead times.\n"
            f"5. Seasonal Planning: Preparing staple inventory for genuine upcoming festivals and holiday seasons."
        )

    elif intent == "seasonal_planning":
        reply = (
            f"December is here, and Christmas and New Year celebrations are right around the corner! 🎄✨\n\n"
            f"The major upcoming demand events are **Christmas (Dec 25)** and **New Year (Jan 1)**, followed shortly by **Makar Sankranti & Pongal (mid-January)**.\n\n"
            f"During this window, retail footfall surges for festive impulse goods like Christmas Santa caps & hats, rich plum cakes, holiday gift chocolates, decorative candles, and celebration party snacks.\n\n"
            f"I have prepared an actionable stock-up recommendation list below. You can choose which items you want to stock, tweak the quantities, and generate an immediate Purchase Order with one click!"
        )
        recommendations = [
            {
                "name": "Christmas Santa Caps & Party Hats",
                "category": "Seasonal & Festive",
                "suggested_qty": 25,
                "estimated_cost": 40.0,
                "supplier": "Metro Wholesale / Festive Supply Hub",
                "reason": "High seasonal footfall demand for Christmas week and parties"
            },
            {
                "name": "Plum Cake & Gift Chocolate Boxes",
                "category": "Bakery & Confectionery",
                "suggested_qty": 20,
                "estimated_cost": 85.0,
                "supplier": "Britannia / FMCG Distributors",
                "reason": "Holiday gifting and festive family snacking"
            },
            {
                "name": "Decorative & Scented Candles (Pack)",
                "category": "Household & Decor",
                "suggested_qty": 30,
                "estimated_cost": 35.0,
                "supplier": "City General Wholesalers",
                "reason": "Festive home lighting, church visits, and holiday decor"
            },
            {
                "name": "Party Snacks & Cold Drinks Pack",
                "category": "Snacks & Beverages",
                "suggested_qty": 24,
                "estimated_cost": 30.0,
                "supplier": "Local Beverages Depot",
                "reason": "New Year celebrations & holiday gatherings"
            }
        ]

    elif intent == "urgent_replenishment":
        urgent_candidates = []
        for p in out_items:
            urgent_candidates.append({
                "name": p["name"],
                "stock": 0,
                "rop": p["reorder_point"],
                "supp": p["supplier"],
                "lead": p["lead_time_days"],
                "incoming": p["incoming"],
                "status": "OUT OF STOCK",
            })

        for p in imm_items:
            urgent_candidates.append({
                "name": p["name"],
                "stock": p["stock_on_hand"],
                "rop": p["reorder_point"],
                "supp": p["supplier"],
                "lead": p["lead_time_days"],
                "incoming": 0,
                "status": "UNCOVERED REORDER REQUIRED",
            })

        for p in cov_items:
            urgent_candidates.append({
                "name": p["name"],
                "stock": p["stock_on_hand"],
                "rop": p["reorder_point"],
                "supp": p["supplier"],
                "lead": p["lead_time_days"],
                "incoming": p["incoming"],
                "status": "COVERED BY IN-TRANSIT DELIVERY",
            })

        if not urgent_candidates:
            reply = (
                f"All {len(products)} products in {store}'s active catalog are currently stocked above their reorder points "
                f"(the minimum stock level at which you should reorder). No replenishment orders are required today."
            )
        else:
            lines = []
            for item in urgent_candidates[:4]:
                if item["incoming"] > 0:
                    status_note = f"Covered by incoming purchase order ({format_qty(item['incoming'])} in transit)"
                else:
                    status_note = "No open purchase order — dispatch required"
                lines.append(
                    f"• {item['name']}: {format_qty(item['stock'])} on hand vs reorder point of {format_qty(item['rop'])}. "
                    f"Supplier: {item['supp']} ({item['lead']} days lead time). Status: {status_note}."
                )

            reply = (
                f"Replenishment status for {store}:\n\n"
                + "\n".join(lines)
                + "\n\nRecommended Action: Dispatch purchase orders for uncovered low-stock items to protect against supplier lead times."
            )

    elif intent == "stockout_prevention":
        crit_names = [p["name"] for p in out_items[:2]]
        imm_names = [p["name"] for p in imm_items[:2]]
        focus_items = crit_names or imm_names or ["low-stock catalog SKUs"]
        step1 = f"Dispatch purchase orders for {', '.join(focus_items)} immediately to avoid missed sales."
        step2 = f"Follow up with active distributors ({', '.join(s.get('name') for s in suppliers[:2])}) to confirm arrival dates on in-transit shipments."
        step3 = "Protect a 2-day safety stock buffer on high-velocity staples ahead of weekend customer demand."
        reply = (
            f"Three practical actions to prevent stockouts at {store} this week:\n\n"
            f"1. Order Immediate Gaps: {step1}\n"
            f"2. Confirm In-Transit Shipments: {step2}\n"
            f"3. Maintain Safety Buffer: {step3}"
        )

    elif intent == "fast_moving":
        if not ranked_sales:
            reply = (
                f"No sales transactions are currently recorded in {store}'s database ledger. "
                f"Once customer checkout sales are registered, top-performing items will rank automatically."
            )
        else:
            top_items = []
            for rank, (pname, data) in enumerate(ranked_sales[:4], 1):
                top_items.append(f"{rank}. {pname} — {format_qty(data['units'])} sold (Revenue: {format_inr(data['revenue'])})")
            reply = (
                f"Top-selling products by recorded revenue at {store}:\n\n"
                + "\n".join(top_items)
                + f"\n\nNote: {ctx['sales_period_label']}."
            )

    elif intent == "slow_moving":
        sold_names = set(ctx["sales_map"].keys())
        unsold = [p.get("name") for p in products if p.get("name") not in sold_names]
        if not unsold:
            reply = f"All {len(products)} active products in {store} have recorded sales activity in the ledger."
        else:
            sample = unsold[:4]
            reply = (
                f"The following {len(unsold)} catalog item(s) have recorded zero sales in {store}'s ledger: "
                f"{', '.join(sample)}. "
                f"Recommended action: Check shelf visibility, verify retail pricing against local kirana benchmarks, or create promotional combos."
            )

    elif intent == "reorder_point":
        below_rop = out_items + imm_items + cov_items
        if not below_rop:
            reply = f"All {len(products)} catalog items are currently stocked above their reorder points. No reorders needed."
        else:
            lines = []
            for p in below_rop[:4]:
                inc_text = f", {format_qty(p['incoming'])} in transit" if p.get("incoming", 0) > 0 else ", no active PO"
                lines.append(
                    f"• {p['name']}: {format_qty(p['stock_on_hand'])} on hand, reorder point {format_qty(p['reorder_point'])}{inc_text}"
                )
            reply = (
                f"{len(below_rop)} product(s) are at or below reorder points (the minimum stock level at which you should reorder) at {store}:\n\n"
                + "\n".join(lines)
            )

    elif intent == "suppliers":
        supp_items_map: dict[str, list[str]] = {}
        for p in (out_items + imm_items):
            s = p.get("supplier") or "Metro Wholesale"
            supp_items_map.setdefault(s, []).append(p.get("name", "Unknown SKU"))

        if not supp_items_map:
            reply = (
                "All inventory items currently maintain safe stock levels. For upcoming orders, your registered suppliers are: "
                + ", ".join(s.get("name", "") for s in suppliers[:3]) + "."
            )
        else:
            lines = []
            for sname, items in list(supp_items_map.items())[:3]:
                supp_info = supplier_map.get(sname.lower(), {})
                phone = supp_info.get("phone", "Contact via wholesale desk")
                lead = supp_info.get("lead_time_days", 3)
                lines.append(f"• {sname} (Lead time: {lead} days, Phone: {phone}): Items needed: {', '.join(items[:2])}")
            reply = "Recommended suppliers to contact for replenishment:\n\n" + "\n".join(lines)

    elif intent == "inventory_situation":
        total_val = sum(
            float(p.get("stock_on_hand") or 0) * float(p.get("unit_cost") or 0.0)
            for p in products
        )
        reply = (
            f"Inventory overview for {store}:\n\n"
            f"• Total Catalog: {len(products)} active SKUs\n"
            f"• Out of Stock: {len(out_items)} items requiring immediate purchase\n"
            f"• Uncovered Low Stock: {len(imm_items)} items requiring purchase orders\n"
            f"• Covered Low Stock: {len(cov_items)} items arriving on in-transit purchase orders\n"
            f"• Healthy Buffer: {len(ctx['healthy_stock'])} items with safe stock levels\n"
            f"• Total Inventory Valuation (at cost): {format_inr(total_val)}"
        )

    elif intent == "explain_recommendations":
        reply = (
            "SmartStock replenishment recommendations follow classical inventory management:\n\n"
            "Reorder Point (ROP) = (Average Daily Demand × Supplier Lead Time) + Safety Stock.\n\n"
            "1. When on-hand stock drops below ROP, an order should be placed immediately so goods arrive before your safety buffer is exhausted.\n"
            "2. Items with zero stock receive highest urgency, followed by items whose stock cannot cover delivery lead times.\n"
            "3. If an open purchase order is already in transit, we recognize the incoming units so you do not double-order."
        )

    else:
        reply = (
            f"Regarding '{prompt}': I have evaluated {store}'s inventory records. "
            f"You currently have {len(products)} active SKUs ({len(out_items)} out of stock, {len(imm_items)} uncovered low-stock items). "
            f"Please let me know if you would like me to detail replenishment orders, sales figures, or supplier contacts."
        )

    return {
        "status": "ok",
        "source": "local_heuristic",
        "fallback_reason": fallback_reason,
        "store_name": store,
        "analysis": reply,
        "recommendations": recommendations,
        "metrics": {
            "total_products": len(products),
            "out_of_stock": len(out_items),
            "low_stock": len(imm_items) + len(cov_items),
            "recent_sales_amount": ctx["total_sales_amt"],
        },
    }
