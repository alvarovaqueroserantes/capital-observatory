"""Deploy as a Windmill script (for example `daily_digest`) in your workspace.

Schedule this after market close. It only reads the collector's read-only
``/digest`` route; it never collects data or activates a source.
"""

import json
from urllib.request import urlopen


def main():
    with urlopen("http://collector:8080/digest", timeout=10) as response:
        return json.load(response)
