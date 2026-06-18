"""Local LLM judge (Ollama). Compares an actual response against the golden and
returns a structured verdict. The deterministic gate in runner.py runs first;
the judge only answers the fuzzy 'is this the same correct result?' question,
ignoring volatile fields (ids, timestamps, ...). Ported from judge.js."""
import json

import requests


def _build_prompt(endpoint_name, purpose, expected, actual, volatile_fields):
    return "\n".join([
        "You are a strict API test judge. Decide whether the ACTUAL response is a correct,",
        "healthy result for this endpoint, compared to the EXPECTED (golden) response.",
        "",
        f"ENDPOINT: {endpoint_name}",
        f"PURPOSE: {purpose or '(none provided)'}",
        "",
        "Rules:",
        f"- IGNORE these volatile/dynamic fields when comparing values: {', '.join(volatile_fields) or '(none)'}.",
        "- Compare STRUCTURE (same keys/shape) and MEANINGFUL values, not dynamic data.",
        "- A 2xx status that actually contains an error message is a FAIL.",
        "- Missing fields, wrong values, or a different shape is a FAIL.",
        '- If you cannot confidently decide, use "REVIEW".',
        "",
        "EXPECTED (golden):",
        "```json",
        json.dumps(expected, indent=2, ensure_ascii=False),
        "```",
        "",
        "ACTUAL:",
        "```json",
        json.dumps(actual, indent=2, ensure_ascii=False),
        "```",
        "",
        "Respond ONLY with JSON of this exact shape:",
        '{"verdict":"PASS|FAIL|REVIEW","confidence":0.0-1.0,"reason":"short explanation","differences":["..."]}',
    ])


def judge(cfg, endpoint_name, purpose, expected, actual):
    """Return {verdict, confidence, reason, differences}."""
    o = cfg.get("ollama", {})
    if not o.get("enabled"):
        return {"verdict": "REVIEW", "confidence": 0, "reason": "Ollama disabled in config", "differences": []}

    prompt = _build_prompt(endpoint_name, purpose, expected, actual, cfg.get("volatileFields", []))
    host = o.get("host", "http://localhost:11434")
    timeout = (o.get("timeoutMs", 60000)) / 1000.0

    try:
        res = requests.post(
            f"{host}/api/chat",
            json={
                "model": o.get("model"),
                "format": "json",
                "stream": False,
                "options": {"temperature": 0},
                "messages": [
                    {"role": "system", "content": "You are a precise JSON-only API test judge."},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=timeout,
        )
    except requests.RequestException as exc:
        return {"verdict": "REVIEW", "confidence": 0, "reason": f"Ollama call failed: {exc}", "differences": []}

    if res.status_code != 200:
        return {"verdict": "REVIEW", "confidence": 0,
                "reason": f"Ollama HTTP {res.status_code}: {res.text[:160]}", "differences": []}

    try:
        content = res.json().get("message", {}).get("content", "")
    except ValueError:
        content = ""
    try:
        parsed = json.loads(content)
    except (ValueError, TypeError):
        return {"verdict": "REVIEW", "confidence": 0,
                "reason": f"Could not parse judge output: {content[:160]}", "differences": []}

    diffs = parsed.get("differences")
    return {
        "verdict": str(parsed.get("verdict", "REVIEW")).upper(),
        "confidence": parsed.get("confidence") if isinstance(parsed.get("confidence"), (int, float)) else None,
        "reason": parsed.get("reason", ""),
        "differences": diffs if isinstance(diffs, list) else [],
    }
