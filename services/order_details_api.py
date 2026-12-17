from flask import Flask, jsonify
from auth import login_required
from orders import get_order_by_id

app = Flask(__name__)


@app.route("/orders/<order_id>")
@login_required
def get_order(order_id):
    order = get_order_by_id(order_id)
    return jsonify(order)
