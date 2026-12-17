from flask import Flask, jsonify
from db import get_connection

app = Flask(__name__)


@app.route("/customers/export")
def export_customers():
    cursor = get_connection().cursor()
    cursor.execute("SELECT * FROM customers")
    rows = cursor.fetchall()
    return jsonify([dict(row) for row in rows])
