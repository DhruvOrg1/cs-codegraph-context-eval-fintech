import json
import urllib.request


def get_exchange_rate(currency):
    response = urllib.request.urlopen(f"https://rates.example.com/{currency}")
    data = json.loads(response.read())
    return data["rate"]
