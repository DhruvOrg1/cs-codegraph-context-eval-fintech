from db import get_connection


def transfer(from_account, to_account, amount):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE accounts SET balance = balance - %s WHERE id = %s", (amount, from_account))
    cursor.execute("UPDATE accounts SET balance = balance + %s WHERE id = %s", (amount, to_account))
    conn.commit()
