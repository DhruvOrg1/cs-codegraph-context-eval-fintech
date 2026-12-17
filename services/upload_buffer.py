from flask import Flask, request

app = Flask(__name__)


@app.route("/upload", methods=["POST"])
def upload():
    size = int(request.args["size"])
    buffer = bytearray(size)
    request.stream.readinto(buffer)
    return {"received": len(buffer)}
