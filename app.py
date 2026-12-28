@app.route(
    "/invoices/new",
    methods=["GET", "POST"]
)
@login_required
def invoice_new():

    db = load()

    packages_list = db.get("packages", [])

    addons_list = db.get("addons", [])

    if request.method == "GET":

        return render_template(
            "invoice_form.html",
            db=db,
            s=db["settings"],
            packages=packages_list,
            addons=addons_list
        )

    client = request.form.get(
        "client",
        ""
    ).strip()

    if not client:

        flash("Please enter client name.")

        return redirect(url_for("invoice_new"))

    items = []

    # SELECTED PACKAGE

    package_id = request.form.get(
        "package_id",
        ""
    ).strip()

    package_days = safe_days(
        request.form.get("package_days", 1)
    )

    if package_id:

        selected_package = next(
            (
                p for p in packages_list
                if str(p.get("id")) == package_id
            ),
            None
        )

        if not selected_package:

            flash("Selected package was not found.")

            return redirect(url_for("invoice_new"))

        package_rate = max(
            0,
            number(selected_package.get("price"))
        )

        items.append({

            "name": selected_package.get(
                "name",
                "Package"
            ),

            "qty": 1,

            "rate": package_rate,

            "days": package_days,

            "pricing_type": "fixed",

            "amount": round(package_rate, 2)

        })

    # ALL SELECTED ADD-ONS
    # EVERY ADD-ON WILL BE CHARGED PER DAY

    selected_addon_ids = request.form.getlist(
        "addon_ids"
    )

    for addon_id in selected_addon_ids:

        addon = next(
            (
                a for a in addons_list
                if str(a.get("id")) == str(addon_id)
            ),
            None
        )

        if not addon:
            continue

        addon_qty = quantity(
            request.form.get(
                f"addon_qty_{addon_id}",
                1
            )
        )

        addon_days = safe_days(
            request.form.get(
                f"addon_days_{addon_id}",
                1
            )
        )

        addon_rate = max(
            0,
            number(addon.get("price"))
        )

        # EVERY ADD-ON MULTIPLIES BY DAYS

        amount = (
            addon_qty
            * addon_rate
            * addon_days
        )

        items.append({

            "name": addon.get(
                "name",
                "Add-on"
            ),

            "qty": addon_qty,

            "rate": addon_rate,

            "days": addon_days,

            "pricing_type": "per_day",

            "amount": round(amount, 2)

        })

    # CUSTOM SERVICES

    names = request.form.getlist("item_name[]")

    quantities = request.form.getlist("item_qty[]")

    rates = request.form.getlist("item_rate[]")

    days_list = request.form.getlist("item_days[]")

    pricing_types = request.form.getlist(
        "item_pricing_type[]"
    )

    for index, name in enumerate(names):

        name = name.strip()

        if not name:
            continue

        qty = quantity(
            quantities[index]
            if index < len(quantities)
            else 1
        )

        rate = max(
            0,
            number(
                rates[index]
                if index < len(rates)
                else 0
            )
        )

        days = safe_days(
            days_list[index]
            if index < len(days_list)
            else 1
        )

        pricing_type = (
            pricing_types[index]
            if index < len(pricing_types)
            else "fixed"
        )

        if pricing_type not in ["fixed", "per_day"]:
            pricing_type = "fixed"

        if pricing_type == "per_day":

            amount = qty * rate * days

        else:

            amount = qty * rate

        items.append({

            "name": name,

            "qty": qty,

            "rate": rate,

            "days": days,

            "pricing_type": pricing_type,

            "amount": round(amount, 2)

        })

    if not items:

        flash("Please add at least one invoice item.")

        return redirect(url_for("invoice_new"))

    # INVOICE CALCULATION

    subtotal = sum(
        number(item.get("amount"))
        for item in items
    )

    discount = max(
        0,
        number(request.form.get("discount"))
    )

    discount = min(
        discount,
        subtotal
    )

    gst_rate = max(
        0,
        number(request.form.get("gst_rate"))
    )

    taxable = max(
        0,
        subtotal - discount
    )

    gst = taxable * gst_rate / 100

    total = taxable + gst

    paid = max(
        0,
        number(request.form.get("paid"))
    )

    paid = min(
        paid,
        total
    )

    balance = max(
        0,
        total - paid
    )

    invoice = {

        "id": uuid.uuid4().hex,

        "number": generate_invoice_number(db),

        "share_token": generate_invoice_token(db),

        "quote_id": "",

        "quote_number": "",

        "client": client,

        "mobile": request.form.get(
            "mobile",
            ""
        ).strip(),

        "email": request.form.get(
            "email",
            ""
        ).strip(),

        "event": request.form.get(
            "event",
            ""
        ).strip(),

        "venue": request.form.get(
            "venue",
            ""
        ).strip(),

        "dates": request.form.get(
            "dates",
            ""
        ).strip(),

        "items": items,

        "subtotal": round(subtotal, 2),

        "discount": round(discount, 2),

        "gst_rate": gst_rate,

        "gst": round(gst, 2),

        "total": round(total, 2),

        "advance": round(paid, 2),

        "paid": round(paid, 2),

        "balance": round(balance, 2),

        "status": "Paid" if balance <= 0 else "Unpaid",

        "created": datetime.now().isoformat()

    }

    db.setdefault("invoices", []).append(invoice)

    save(db)

    flash("Invoice created successfully.")

    return redirect(
        url_for(
            "invoice_view",
            invoice_id=invoice["id"]
        )
    )
