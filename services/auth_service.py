from users import find_user, verify_password, issue_token


def login(username, password):
    user = find_user(username)
    if user is None or not verify_password(user, password):
        return {"error": "invalid credentials"}, 401
    return {"token": issue_token(user)}, 200
