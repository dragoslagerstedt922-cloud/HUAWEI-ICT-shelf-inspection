"""Create a shareable export without embedded authentication values."""
import json
from pathlib import Path


def sanitize(value):
    if isinstance(value, dict):
        for key in list(value):
            if key.lower() in {"auth_key", "api_key", "apikey", "password", "secret", "access_token", "refresh_token", "provider_auth_data"}:
                value[key] = {} if isinstance(value[key], dict) else ""
            elif key == "auth_info" and isinstance(value[key], str):
                value[key] = "{}"
            else:
                sanitize(value[key])
    elif isinstance(value, list):
        for item in value:
            sanitize(item)
    return value


if __name__ == "__main__":
    import sys
    source, destination = map(Path, sys.argv[1:3])
    records = [sanitize(json.loads(line)) for line in source.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    destination.write_text("\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n", encoding="utf-8")
    print(f"Sanitized {len(records)} records")
