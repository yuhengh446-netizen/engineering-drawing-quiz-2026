"""Read the MCT fields used by the workshop from WorkBuddy Cloud."""

import json
import math
import re
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode, urlsplit

RESULT_FIELDS = (
    "id", "session_id", "part", "name", "class_name", "correct", "total", "created_at",
)
RESULT_SELECT = ",".join((*RESULT_FIELDS, "exam_version:summary->>exam_version", "trials"))
PAGE_SIZE = 100


class MctSourceError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _positive_number(value):
    if isinstance(value, str):
        value = value.strip()
        if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value):
            return None
    elif isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) and number > 0 else None


def mean_item_seconds(total, trials):
    """Use every item's recorded response time, including incorrect responses."""
    if not isinstance(trials, list) or not trials or _positive_number(total) != len(trials):
        return None
    seen = {"no": set(), "item_id": set()}
    seconds = 0.0
    for trial in trials:
        if not isinstance(trial, dict):
            return None
        milliseconds = _positive_number(trial.get("rt_ms"))
        if milliseconds is None:
            return None
        for key, identifiers in seen.items():
            value = trial.get(key)
            if value is None:
                continue
            identifier = str(value).strip()
            if identifier:
                if identifier in identifiers:
                    return None
                identifiers.add(identifier)
        seconds += milliseconds / 1000
    return seconds / len(trials)


def read_mct_results(endpoint, publishable_key):
    """Use the same filtered and ordered WorkBuddy query as the cloud board."""
    url = urlsplit(endpoint)
    base_path = url.path.rstrip("/") + "/.cloud/database/rest/results"
    connection = HTTPSConnection(url.hostname, url.port, timeout=8)
    rows = []
    offset = 0
    try:
        while True:
            query = urlencode({
                "select": RESULT_SELECT,
                "part": "eq.mct",
                "order": "created_at.desc,id.desc",
                "offset": offset,
                "limit": PAGE_SIZE,
            })
            connection.request("GET", base_path + "?" + query, headers={
                "Accept": "application/json",
                "x-wb-webapp-access-key": publishable_key,
            })
            response = connection.getresponse()
            if response.status in (401, 403):
                raise MctSourceError("source_forbidden")
            if response.status not in (200, 206):
                raise MctSourceError("source_unavailable")
            batch = json.load(response)
            if not isinstance(batch, list) or any(
                not isinstance(row, dict) or row.get("part") != "mct" for row in batch
            ):
                raise MctSourceError("source_unavailable")
            for row in batch:
                result = {field: row.get(field) for field in RESULT_FIELDS}
                result["summary"] = {"exam_version": row.get("exam_version")}
                result["mean_item_seconds"] = mean_item_seconds(row.get("total"), row.get("trials"))
                rows.append(result)
            if len(batch) < PAGE_SIZE:
                return rows
            offset += len(batch)
    except (HTTPException, OSError, ValueError) as exc:
        raise MctSourceError("source_unavailable") from exc
    finally:
        connection.close()
