import re
import time
import uuid
from datetime import date, datetime
from html import escape

from flask import Blueprint, Response, jsonify, render_template, request
from database import get_db

nafiul_bp = Blueprint("nafiul", __name__)


def error(message, status):
    return jsonify({"success": False, "error": message}), status


def current_user_id():
    raw = request.headers.get("X-User-Id") or request.args.get("user_id")
    if raw and raw.isdigit():
        user = get_db().execute("SELECT id FROM users WHERE id = ?", (int(raw),)).fetchone()
        if user:
            return user["id"]
    return None


def get_booking(booking_id):
    return get_db().execute(
        """SELECT b.*, r.category, r.price_per_night, r.hotel_id, h.name AS hotel_name
           FROM bookings b
           JOIN rooms r  ON r.id = b.room_id
           JOIN hotels h ON h.id = r.hotel_id
           WHERE b.id = ?""",
        (booking_id,),
    ).fetchone()


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


# ===========================================================================
# FEATURE 01: DEMO PAYMENT GATEWAY & RECEIPT GENERATOR
# ===========================================================================
METHODS = ("card", "mfs", "bank")
MFS_OPERATORS = ("bkash", "nagad", "rocket", "upay")


def validate_payment_details(method, data):
    if method == "card":
        name = str(data.get("cardholder_name", "")).strip()
        number = re.sub(r"[\s-]", "", str(data.get("card_number", "")))
        expiry = str(data.get("expiry", "")).strip()
        cvv = str(data.get("cvv", "")).strip()
        if not name:
            return "cardholder_name is required"
        if not re.fullmatch(r"\d{13,19}", number):
            return "card_number must be 13 to 19 digits"
        m = re.fullmatch(r"(0[1-9]|1[0-2])/(\d{2})", expiry)
        if not m:
            return "expiry must be in MM/YY format"
        today = date.today()
        if (2000 + int(m.group(2)), int(m.group(1))) < (today.year, today.month):
            return "Card has expired"
        if not re.fullmatch(r"\d{3,4}", cvv):
            return "cvv must be 3 or 4 digits"
    elif method == "mfs":
        operator = str(data.get("operator", "")).strip().lower()
        number = str(data.get("number", "")).strip()
        otp = str(data.get("otp", "")).strip()
        if operator not in MFS_OPERATORS:
            return "operator must be one of: bKash, Nagad, Rocket, Upay"
        if not re.fullmatch(r"01[3-9]\d{8}", number):
            return "number must be a valid 11-digit Bangladeshi mobile number"
        if not re.fullmatch(r"\d{6}", otp):
            return "otp must be 6 digits"
    elif method == "bank":
        bank = str(data.get("bank_name", "")).strip()
        account = str(data.get("account_number", "")).strip()
        branch = str(data.get("branch", "")).strip()
        if not bank:
            return "bank_name is required"
        if not re.fullmatch(r"\d{8,20}", account):
            return "account_number must be 8 to 20 digits"
        if not branch:
            return "branch is required"
    return None


def mock_gateway(method, data):
    if method == "card":
        number = re.sub(r"[\s-]", "", str(data["card_number"]))
        ref = "Card ending " + number[-4:]
        if number.endswith("0002"):
            return False, "Card declined by issuer (insufficient funds)", ref
        return True, None, ref
    if method == "mfs":
        operator = str(data["operator"]).strip().lower()
        number = str(data["number"]).strip()
        ref = f"{operator} {number[:3]}******{number[-2:]}"
        if str(data["otp"]).strip() != "123456":
            return False, "Invalid OTP", ref
        return True, None, ref
    account = str(data["account_number"]).strip()
    ref = f"{str(data['bank_name']).strip()} A/C ending {account[-4:]}"
    if account.endswith("0000"):
        return False, "Bank account has insufficient balance", ref
    return True, None, ref


def build_receipt(txn_id):
    row = get_db().execute(
        """SELECT p.*, b.check_in, b.check_out, b.nights, b.room_total, b.souvenir_total,
                  b.souvenir_note, b.confirmation_code, r.category, h.name AS hotel_name,
                  u.name AS guest_name
           FROM payments p
           JOIN bookings b ON b.id = p.booking_id
           JOIN rooms r    ON r.id = b.room_id
           JOIN hotels h   ON h.id = r.hotel_id
           JOIN users u    ON u.id = p.user_id
           WHERE p.transaction_id = ?""",
        (txn_id,),
    ).fetchone()
    if row is None:
        return None
    items = [{
        "description": f"{row['category']} - {row['hotel_name']} ({row['check_in']} to {row['check_out']})",
        "qty": row["nights"],
        "rate": row["room_total"] // row["nights"],
        "amount": row["room_total"],
    }]
    if row["souvenir_total"]:
        items.append({
            "description": row["souvenir_note"] or "Souvenirs",
            "qty": 1,
            "rate": row["souvenir_total"],
            "amount": row["souvenir_total"],
        })
    return {
        "invoice_no": row["invoice_no"],
        "date": row["created_at"],
        "transaction_id": row["transaction_id"],
        "booking_id": row["booking_id"],
        "guest_name": row["guest_name"],
        "method": row["method"],
        "payment_reference": row["payment_reference"],
        "items": items,
        "total": row["amount"],
        "currency": "BDT",
        "status": "PAID",
        "confirmation_code": row["confirmation_code"],
    }


@nafiul_bp.route("/api/payment/summary/<int:booking_id>", methods=["GET"])
def payment_summary(booking_id):
    uid = current_user_id()
    if uid is None:
        return error("Authentication required: send a valid X-User-Id header", 401)
    b = get_booking(booking_id)
    if b is None:
        return error("Booking not found", 404)
    if b["user_id"] != uid:
        return error("This booking belongs to another user", 403)

    items = [{
        "description": f"{b['nights']} nights x {b['room_total'] // b['nights']}",
        "amount": b["room_total"],
    }]
    if b["souvenir_total"]:
        items.append({"description": b["souvenir_note"] or "Souvenirs", "amount": b["souvenir_total"]})
    return jsonify({
        "success": True,
        "booking_id": b["id"],
        "hotel": b["hotel_name"],
        "room_category": b["category"],
        "check_in": b["check_in"],
        "check_out": b["check_out"],
        "nights": b["nights"],
        "items": items,
        "total": b["total_amount"],
        "currency": "BDT",
        "booking_status": b["status"],
        "payment_status": b["payment_status"],
    })


@nafiul_bp.route("/api/payment/checkout", methods=["POST"])
def payment_checkout():
    uid = current_user_id()
    if uid is None:
        return error("Authentication required: send a valid X-User-Id header", 401)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("Request body must be valid JSON", 400)

    booking_id = data.get("booking_id")
    method = str(data.get("method", "")).strip().lower()
    if not is_int(booking_id):
        return error("booking_id (integer) is required", 400)
    if method not in METHODS:
        return error("method must be one of: card, mfs, bank", 400)

    b = get_booking(booking_id)
    if b is None:
        return error("Booking not found", 404)
    if b["user_id"] != uid:
        return error("This booking belongs to another user", 403)
    if b["status"] == "cancelled":
        return error("A cancelled booking cannot be paid", 409)
    if b["payment_status"] == "paid":
        return error("This booking is already paid", 409)

    problem = validate_payment_details(method, data)
    if problem:
        return error(problem, 400)

    time.sleep(1.5)
    approved, reason, reference = mock_gateway(method, data)

    db = get_db()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    txn_id = "TXN" + uuid.uuid4().hex[:12].upper()

    if not approved:
        db.execute(
            """INSERT INTO payments (transaction_id, booking_id, user_id, method, payment_reference,
                                     amount, status, failure_reason, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (txn_id, booking_id, uid, method, reference, b["total_amount"], "failed", reason, now),
        )
        db.commit()
        return jsonify({
            "success": False,
            "status": "DECLINED",
            "title": "Payment Declined",
            "message": "Booking Not Confirmed. Your payment was not completed.",
            "reason": reason,
            "transaction_id": txn_id,
        }), 402

    cur = db.execute(
        """INSERT INTO payments (transaction_id, booking_id, user_id, method, payment_reference,
                                 amount, status, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (txn_id, booking_id, uid, method, reference, b["total_amount"], "success", now),
    )
    db.execute("UPDATE payments SET invoice_no = ? WHERE id = ?",
               (f"INV-{100000 + cur.lastrowid}", cur.lastrowid))
    db.execute("UPDATE bookings SET payment_status = 'paid' WHERE id = ?", (booking_id,))
    db.commit()

    return jsonify({
        "success": True,
        "status": "PAID",
        "title": "Payment Successful",
        "message": "Your booking is confirmed and a receipt was sent to your email",
        "receipt": build_receipt(txn_id),
    }), 200


@nafiul_bp.route("/api/payment/receipt/<txn_id>", methods=["GET"])
def payment_receipt(txn_id):
    uid = current_user_id()
    if uid is None:
        return error("Authentication required: send a valid X-User-Id header", 401)
    receipt = build_receipt(txn_id)
    if receipt is None or receipt["status"] != "PAID":
        return error("Receipt not found", 404)
    owner = get_db().execute("SELECT user_id FROM payments WHERE transaction_id = ?", (txn_id,)).fetchone()
    if owner["user_id"] != uid:
        return error("This receipt belongs to another user", 403)
    return jsonify({"success": True, "receipt": receipt})


@nafiul_bp.route("/api/payment/invoice/<txn_id>", methods=["GET"])
def payment_invoice(txn_id):
    uid = current_user_id()
    if uid is None:
        return error("Authentication required: send X-User-Id header or ?user_id=", 401)
    receipt = build_receipt(txn_id)
    if receipt is None:
        return error("Invoice not found", 404)
    owner = get_db().execute("SELECT user_id FROM payments WHERE transaction_id = ?", (txn_id,)).fetchone()
    if owner["user_id"] != uid:
        return error("This invoice belongs to another user", 403)

    rows = "".join(
        f"<tr><td>{escape(i['description'])}</td><td>{i['qty']}</td>"
        f"<td>{i['rate']:,}</td><td>{i['amount']:,}</td></tr>"
        for i in receipt["items"]
    )
    page = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Invoice {escape(receipt['invoice_no'])}</title>
<style>
 body {{ font-family: Arial, sans-serif; background:#e9cbb5; padding:30px; }}
 .card {{ max-width:640px; margin:auto; background:#f5f1ee; padding:30px; }}
 h1 {{ color:#1b3a30; margin:0; }} table {{ width:100%; border-collapse:collapse; margin:20px 0; }}
 th,td {{ text-align:left; padding:8px; border-bottom:1px solid #999; }}
 .paid {{ background:#1b3a30; color:#fff; padding:4px 14px; border-radius:12px; }}
 .total {{ text-align:right; font-size:22px; color:#1b3a30; }}
 button {{ margin-top:20px; padding:10px 22px; background:#1b3a30; color:#fff; border:0; border-radius:14px; }}
 @media print {{ button {{ display:none; }} body {{ background:#fff; }} }}
</style></head><body><div class="card">
 <h1>GhurboDesh</h1><div>National Tourism, Bangladesh</div>
 <h2 style="text-align:right">INVOICE</h2>
 <div style="text-align:right">No: {escape(receipt['invoice_no'])}<br>Date: {escape(receipt['date'])}<br>
 Guest: {escape(receipt['guest_name'])}</div>
 <table><tr><th>Description</th><th>Qty</th><th>Rate</th><th>Amount</th></tr>{rows}</table>
 <div>Transaction ID: {escape(receipt['transaction_id'])}</div>
 <div>Method: {escape(receipt['method'])} ({escape(receipt['payment_reference'])})</div>
 <p class="total">Total <span class="paid">PAID</span> BDT {receipt['total']:,}</p>
 <div>Enjoy the travel &nbsp;|&nbsp; Confirmation CODE: {escape(receipt['confirmation_code'])}</div>
 <button onclick="window.print()">Print / Save as PDF</button>
</div></body></html>"""
    return Response(page, mimetype="text/html")


# ===========================================================================
# FEATURE 02: VERIFIED GUEST REVIEW SYSTEM
# ===========================================================================
@nafiul_bp.route("/api/hotels/<int:hotel_id>/reviews", methods=["GET"])
def list_reviews(hotel_id):
    db = get_db()
    if db.execute("SELECT id FROM hotels WHERE id = ?", (hotel_id,)).fetchone() is None:
        return error("Hotel not found", 404)
    try:
        page = int(request.args.get("page", 1))
        per_page = int(request.args.get("per_page", 3))
    except ValueError:
        return error("page and per_page must be integers", 400)
    if page < 1 or per_page < 1 or per_page > 50:
        return error("page must be >= 1 and per_page must be between 1 and 50", 400)

    total = db.execute("SELECT COUNT(*) FROM reviews WHERE hotel_id = ?", (hotel_id,)).fetchone()[0]
    rows = db.execute(
        """SELECT rv.id, u.name AS guest_name, rv.rating, rv.comment, rv.created_at
           FROM reviews rv JOIN users u ON u.id = rv.user_id
           WHERE rv.hotel_id = ?
           ORDER BY rv.created_at DESC, rv.id DESC
           LIMIT ? OFFSET ?""",
        (hotel_id, per_page, (page - 1) * per_page),
    ).fetchall()
    total_pages = max(1, -(-total // per_page))
    return jsonify({
        "success": True,
        "hotel_id": hotel_id,
        "reviews": [dict(r) for r in rows],
        "pagination": {
            "page": page, "per_page": per_page, "total_reviews": total,
            "total_pages": total_pages, "has_prev": page > 1, "has_next": page < total_pages,
        },
    })


@nafiul_bp.route("/api/hotels/<int:hotel_id>/rating-summary", methods=["GET"])
def rating_summary(hotel_id):
    db = get_db()
    hotel = db.execute("SELECT * FROM hotels WHERE id = ?", (hotel_id,)).fetchone()
    if hotel is None:
        return error("Hotel not found", 404)
    distribution = {str(s): 0 for s in range(1, 6)}
    for r in db.execute("SELECT rating, COUNT(*) c FROM reviews WHERE hotel_id = ? GROUP BY rating", (hotel_id,)):
        distribution[str(r["rating"])] = r["c"]
    return jsonify({
        "success": True,
        "hotel_id": hotel_id,
        "hotel_name": hotel["name"],
        "average_rating": hotel["avg_rating"],
        "total_reviews": hotel["review_count"],
        "distribution": distribution,
    })


@nafiul_bp.route("/api/bookings/<int:booking_id>/review-eligibility", methods=["GET"])
def review_eligibility(booking_id):
    uid = current_user_id()
    if uid is None:
        return error("Authentication required: send a valid X-User-Id header", 401)
    b = get_booking(booking_id)
    if b is None:
        return error("Booking not found", 404)
    if b["user_id"] != uid:
        return error("This booking belongs to another user", 403)

    already = get_db().execute("SELECT id FROM reviews WHERE booking_id = ?", (booking_id,)).fetchone()
    if b["status"] != "checked_out":
        eligible, reason = False, "Only guests with a completed stay can review"
    elif already:
        eligible, reason = False, "You have already reviewed this stay"
    else:
        eligible, reason = True, "Checked out - review pending"
    return jsonify({
        "success": True,
        "eligible": eligible,
        "reason": reason,
        "booking": {
            "booking_id": b["id"],
            "hotel_id": b["hotel_id"],
            "hotel": b["hotel_name"],
            "room_category": b["category"],
            "check_in": b["check_in"],
            "check_out": b["check_out"],
            "status": b["status"],
        },
    })


@nafiul_bp.route("/api/reviews", methods=["POST"])
def create_review():
    uid = current_user_id()
    if uid is None:
        return error("Authentication required: send a valid X-User-Id header", 401)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("Request body must be valid JSON", 400)

    booking_id = data.get("booking_id")
    rating = data.get("rating")
    comment = data.get("comment")
    if not is_int(booking_id):
        return error("booking_id (integer) is required", 400)
    if not is_int(rating) or not 1 <= rating <= 5:
        return error("rating must be a whole number from 1 to 5", 400)
    if not isinstance(comment, str) or not comment.strip():
        return error("comment is required", 400)
    comment = comment.strip()
    if len(comment) > 1000:
        return error("comment must be 1000 characters or fewer", 400)

    b = get_booking(booking_id)
    if b is None:
        return error("Booking not found", 404)
    if b["user_id"] != uid:
        return error("You can only review your own stay", 403)
    if b["status"] != "checked_out":
        return error("Only guests with a completed stay (checked_out) can review", 403)

    db = get_db()
    if db.execute("SELECT id FROM reviews WHERE booking_id = ?", (booking_id,)).fetchone():
        return error("You have already reviewed this stay", 409)

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur = db.execute(
        "INSERT INTO reviews (booking_id, hotel_id, user_id, rating, comment, created_at) VALUES (?,?,?,?,?,?)",
        (booking_id, b["hotel_id"], uid, rating, comment, now),
    )
    db.commit()

    hotel = db.execute("SELECT avg_rating, review_count FROM hotels WHERE id = ?", (b["hotel_id"],)).fetchone()
    return jsonify({
        "success": True,
        "message": "Thank You For Your Review",
        "review": {
            "id": cur.lastrowid, "booking_id": booking_id, "hotel_id": b["hotel_id"],
            "rating": rating, "comment": comment, "created_at": now,
        },
        "hotel_rating": {"average_rating": hotel["avg_rating"], "total_reviews": hotel["review_count"]},
    }), 201


@nafiul_bp.route("/payment/<int:booking_id>")
def payment_page(booking_id):
    return render_template("payment.html", booking_id=booking_id, user_id=1)


@nafiul_bp.route("/hotels/<int:hotel_id>/reviews-page")
def reviews_page(hotel_id):
    booking_id = request.args.get("booking_id", 3, type=int)
    return render_template("reviews.html", hotel_id=hotel_id, booking_id=booking_id, user_id=1)