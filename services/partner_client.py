import requests


def send_payment_to_partner(payload):
    response = requests.post("https://partner-bank.example.com/payments", json=payload, verify=False)
    return response.json()
