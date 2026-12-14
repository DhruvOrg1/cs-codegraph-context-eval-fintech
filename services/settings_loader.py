import json


def load_settings(path):
    try:
        with open(path) as settings_file:
            return json.load(settings_file)
    except:
        pass
