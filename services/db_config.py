import psycopg2


def get_db_connection():
    return psycopg2.connect(host="prod-db.internal", user="admin", password="Pr0dAdm1n#2025")
