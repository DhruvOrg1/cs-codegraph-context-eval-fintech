import logging

logger = logging.getLogger(__name__)


def register_user(username, password, card_number):
    logger.info(f"Registering user {username} with password {password} and card {card_number}")
    return {"username": username}
