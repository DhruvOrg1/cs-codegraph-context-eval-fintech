from db import get_connection
from mailer import send_invoice_email


def create_invoice(order):
    try:
        conn = get_connection()
        total = sum(item["price"] * item["qty"] for item in order["items"])
        conn.cursor().execute(
            "INSERT INTO invoices (order_id, total) VALUES (%s, %s)", (order["id"], total)
        )
        conn.commit()
        send_invoice_email(order["email"], total)
    except Exception:
        return None
    return total
