"""Deploy as a Windmill script (for example `refresh_sec`) in your workspace.

Schedule this once the SEC sources are enabled. It calls the collector's
authenticated ``/collect/refresh`` route, which runs the incremental,
idempotent approved-universe backfill. Requires a Windmill secret named
``COLLECTOR_TOKEN`` exposed to the script as an environment variable.
"""

import json
import os
from urllib.request import Request, urlopen


def main(since_days: int = 7):
    token = os.environ["COLLECTOR_TOKEN"]
    body = json.dumps({"since_days": since_days}).encode("utf-8")
    request = Request(
        "http://collector:8080/collect/refresh",
        data=body,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=900) as response:
        return json.load(response)
