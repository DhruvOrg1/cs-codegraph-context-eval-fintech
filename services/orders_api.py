import traceback
from flask import Flask, jsonify
from orders import load_order

app = Flask(__name__)


@app.route("/orders/<order_id>/summary")
def order_summary(order_id):
    try:
        return jsonify(load_order(order_id))
    except Exception:
        return jsonify({"error": traceback.format_exc()}), 500
