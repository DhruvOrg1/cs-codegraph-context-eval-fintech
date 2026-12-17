from db import get_connection


def order_report(customer_ids):
    cursor = get_connection().cursor()
    report = []
    for customer_id in customer_ids:
        cursor.execute("SELECT COUNT(*) FROM orders WHERE customer_id = %s", (customer_id,))
        report.append((customer_id, cursor.fetchone()[0]))
    return report
