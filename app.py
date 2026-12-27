{% extends 'base.html' %}
{% block body %}

<style>
.quote-actions{
    display:flex;
    flex-wrap:wrap;
    gap:10px;
    margin-bottom:20px;
}
.approval-box{
    background:#fffdf8;
    border:1px solid #d6b66d;
    border-radius:12px;
    padding:22px;
    margin-top:20px;
    text-align:center;
}
.approve-btn{
    background:#23864b;
    color:white;
    border:0;
    padding:13px 24px;
    border-radius:7px;
    margin:5px;
    cursor:pointer;
}
.reject-btn{
    background:#b83232;
    color:white;
    border:0;
    padding:13px 24px;
    border-radius:7px;
    margin:5px;
    cursor:pointer;
}
.status-badge{
    display:inline-block;
    padding:8px 18px;
    border-radius:20px;
    background:#eee5d3;
    color:#49371c;
    font-weight:bold;
}
@media print{
    .no-print{display:none!important}
}
</style>

<div class="quote-actions no-print">

    <button onclick="window.print()">Print / Save PDF</button>

    {% if not public %}

    <a class="btn dark" target="_blank"
       href="/q/{{ q.token }}">
       Open Client Link
    </a>

    <button class="btn light"
        onclick="navigator.clipboard.writeText(location.origin+'/q/{{ q.token }}')">
        Copy Client Link
    </button>

    {% if q.mobile %}
    <a class="btn"
       target="_blank"
       href="https://wa.me/{{ q.mobile|replace('+','')|replace(' ','')|replace('-','') }}?text={{ ('Namaste ' ~ q.client ~ ', your quotation from ' ~ db.settings.studio ~ ' is ready. Please view it here: ' ~ request.url_root ~ 'q/' ~ q.token)|urlencode }}">
       WhatsApp Share
    </a>
    {% endif %}

    {% endif %}

</div>

<article class="quote {{ q.design }}">

    <div style="display:flex;justify-content:space-between;gap:20px;align-items:center">

        <img class="logo" src="{{ db.settings.logo }}" alt="Studio Logo">

        <div style="text-align:right">
            <h1>{{ db.settings.studio }}</h1>
            <i>{{ db.settings.tagline }}</i>
            <p>{{ db.settings.phone }} · {{ db.settings.email }}</p>
        </div>

    </div>

    <hr>

    <h2>QUOTATION</h2>

    <div class="grid">

        <div>
            <b>Prepared for</b><br>
            {{ q.client }}<br>
            {{ q.mobile }}<br>
            {{ q.email }}
        </div>

        <div>
            <b>Quotation No:</b> {{ q.number }}<br>
            <b>Event:</b> {{ q.event }}<br>
            <b>Venue:</b> {{ q.venue }}<br>
            <b>Dates:</b> {{ q.dates }}
        </div>

    </div>

    <table style="margin-top:25px">

        <tr>
            <th>Service / Package</th>
            <th>Qty</th>
            <th>Rate</th>
            <th>Amount</th>
        </tr>

        {% for i in q['items'] %}

        <tr>
            <td>{{ i.name }}</td>
            <td>{{ i.qty }}</td>
            <td>₹{{ '%.2f'|format(i.rate) }}</td>
            <td>₹{{ '%.2f'|format(i.qty * i.rate) }}</td>
        </tr>

        {% endfor %}

    </table>

    <div class="total">

        <p>Subtotal: ₹{{ '%.2f'|format(q.subtotal) }}</p>

        <p>Discount: ₹{{ '%.2f'|format(q.discount) }}</p>

        <p>GST ({{ q.gst_rate }}%): ₹{{ '%.2f'|format(q.gst) }}</p>

        <h2>Total: ₹{{ '%.2f'|format(q.total) }}</h2>

        <p>Advance: ₹{{ '%.2f'|format(q.advance) }}</p>

        <h2>Balance: ₹{{ '%.2f'|format(q.balance) }}</h2>

    </div>

    <hr>

    <b>Notes & Terms</b>

    <p>{{ q.notes }}</p>

    <p class="muted">
        Valid until: {{ q.valid or 'As discussed' }}
    </p>

    <p style="text-align:right;margin-top:40px">
        For {{ db.settings.studio }}<br>
        Authorised Signature
    </p>

</article>


{% if public %}

<div class="approval-box no-print">

    <h2>Quotation Approval</h2>

    <p>Current Status:</p>

    <span class="status-badge">{{ q.status }}</span>

    {% if q.status not in ['Accepted','Rejected'] %}

    <p>Please confirm your decision below.</p>

    <form method="POST" action="/q/{{ q.token }}/respond">

        <button type="submit"
                name="response"
                value="Accepted"
                class="approve-btn"
                onclick="return confirm('Are you sure you want to accept this quotation?')">
            ✓ Accept Quotation
        </button>

        <button type="submit"
                name="response"
                value="Rejected"
                class="reject-btn"
                onclick="return confirm('Are you sure you want to reject this quotation?')">
            ✕ Reject Quotation
        </button>

    </form>

    {% else %}

    <h3>Thank you!</h3>
    <p>Your response has been recorded.</p>

    {% endif %}

</div>

{% endif %}


{% if not public %}

<div class="card no-print">

    <form method="post"
          action="/quotes/{{ q.id }}/status"
          class="row">

        <div>

            <label>Quotation Status</label>

            <select name="status">

                {% for s in ['Draft','Sent','Viewed','Accepted','Rejected'] %}

                <option {% if q.status == s %}selected{% endif %}>
                    {{ s }}
                </option>

                {% endfor %}

            </select>

        </div>

        <div>
            <button type="submit">Update Status</button>
        </div>

    </form>

</div>

{% endif %}

{% endblock %}
