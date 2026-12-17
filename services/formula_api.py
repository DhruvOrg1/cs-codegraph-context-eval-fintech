from flask import Flask, request

app = Flask(__name__)


@app.route("/calculate")
def calculate():
    expression = request.args["expr"]
    return {"result": eval(expression)}
