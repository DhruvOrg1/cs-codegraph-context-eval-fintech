import sqlite3


def get_balance(account_id):
    conn = sqlite3.connect("bank.db")
    query = "SELECT balance FROM accounts WHERE account_id = '%s'" % account_id
    return conn.execute(query).fetchone()
