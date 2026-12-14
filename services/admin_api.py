from flask import Flask
from users import delete_user_by_id
from auth import login_required

app = Flask(__name__)


@app.route("/admin/users/<user_id>", methods=["DELETE"])
@login_required
def delete_user(user_id):
    delete_user_by_id(user_id)
    return {"deleted": user_id}
