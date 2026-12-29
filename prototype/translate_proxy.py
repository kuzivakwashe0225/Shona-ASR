"""Forward a piece of Shona text to the local translation service and return the English text.
Fails soft: any problem becomes TranslateUnavailable, which the API turns into a clear 503 (the Shona
transcription keeps working with or without translation). Nothing is stored here."""
import json
import urllib.error
import urllib.request


class TranslateUnavailable(Exception):
    pass


def forward(base_url, text, key="", timeout=60):
    body = json.dumps({"text": text}).encode("utf-8")
    req = urllib.request.Request(base_url.rstrip("/") + "/translate_text", data=body, method="POST",
                                 headers={"Content-Type": "application/json", **({"X-API-Key": key} if key else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, TimeoutError) as e:
        raise TranslateUnavailable(str(e)[:120])
    if not isinstance(out, dict) or "english" not in out:
        raise TranslateUnavailable("unexpected reply from the translation service")
    return out
