import json
import requests


def process_data_and_save(url, filename):
    response = requests.get(url)
    data = response.json()
    if not isinstance(data, list):
        raise ValueError("Data should be a list")
    processed = [item["value"] for item in data if "value" in item]
    totals = {}
    for item in processed:
        totals[item] = totals.get(item, 0) + 1
    report = sorted(totals.items(), key=lambda pair: pair[1], reverse=True)
    with open(filename, "w") as output:
        json.dump({"items": processed, "report": report}, output)
