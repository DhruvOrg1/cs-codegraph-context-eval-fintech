from flask import Flask
from db import reset_all_balances

app = Flask(__name__)


@app.route("/internal/reset-balances", methods=["POST"])
def reset_balances():
    reset_all_balances()
    return {"status": "all balances reset"}
