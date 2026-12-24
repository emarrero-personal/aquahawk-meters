import json
from pathlib import Path


def test_calendar_usage_labels_are_explicit():
    root = Path(__file__).parents[2] / "custom_components" / "aquahawk_meters"
    for path in (root / "strings.json", root / "translations" / "en.json"):
        labels = json.loads(path.read_text())["entity"]["sensor"]
        assert labels["daily"]["name"] == "Calendar day usage"
        assert labels["monthly"]["name"] == "Calendar month usage"
        assert labels["yearly"]["name"] == "Calendar year usage"
        assert labels["last_24_hours"]["name"] == "Last 24 hours"
