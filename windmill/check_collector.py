"""Deploy as a Windmill script (for example `check_collector`) in your workspace."""

import json
from urllib.request import urlopen


def main():
    with urlopen("http://collector:8080/status", timeout=10) as response:
        return json.load(response)
