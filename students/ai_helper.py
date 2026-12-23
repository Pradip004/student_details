"""OpenAI turns a question into JSON filters.
The output is untrusted: it is checked against an allowlist and never used as SQL."""
import json
import re

import requests
from django.conf import settings


class AIServiceError(Exception):
    pass


SYSTEM_PROMPT = """You convert a question about people into a JSON filter object.
Reply with ONE JSON object only. No explanation, no markdown.

Allowed keys (omit any key the question does not mention):
- "department": string (e.g. "CSE")
- "class_name": string
- "roll_number": string (full or partial)
- "name": string (full or partial)
- "marks_gt": number 0-100 (marks greater than)
- "marks_lt": number 0-100 (marks less than)
- "attendance_gt": number 0-100
- "attendance_lt": number 0-100
- "fees_paid": true or false (true = paid, false = pending)
- "limit": integer
- "export_format": "xlsx", "docx" or "pdf" (only if a file is requested)

Examples:
Question: Find CSE people with marks above 80
{{"department": "CSE", "marks_gt": 80}}
Question: Show people with attendance below 75 percent
{{"attendance_lt": 75}}
Question: Show people with pending fees
{{"fees_paid": false}}
Question: Find Priya in ECE
{{"name": "Priya", "department": "ECE"}}
"""

TEXT_KEYS = {"department": 80, "class_name": 40, "roll_number": 30, "name": 120}
NUMBER_KEYS = ("marks_gt", "marks_lt", "attendance_gt", "attendance_lt")
EXPORT_FORMATS = ("xlsx", "docx", "pdf")


def ask_openai(question):
    api_key = settings.OPENAI_API_KEY.strip()
    if not api_key:
        return parse_local_filters(question)

    payload = {
        "model": settings.OPENAI_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question.strip()},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
    }
    try:
        response = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=settings.OPENAI_TIMEOUT,
        )
    except requests.exceptions.ConnectionError:
        return parse_local_filters(question)
    except requests.exceptions.Timeout:
        return parse_local_filters(question)
    except requests.exceptions.RequestException:
        return parse_local_filters(question)

    if response.status_code in (401, 403):
        return parse_local_filters(question)
    if response.status_code == 404:
        return parse_local_filters(question)
    if response.status_code == 429:
        return parse_local_filters(question)
    if response.status_code != 200:
        return parse_local_filters(question)
    try:
        text = response.json()["choices"][0]["message"]["content"]
    except ValueError:
        raise AIServiceError("The AI service sent an unreadable reply.")
    except (KeyError, IndexError, TypeError):
        raise AIServiceError("The AI service sent an unreadable reply.")
    return parse_model_json(text)


def parse_model_json(text):
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        match = re.search(r"\{.*\}", text or "", re.DOTALL)
        if not match:
            raise AIServiceError("The AI did not return a usable answer. Try rephrasing.")
        try:
            data = json.loads(match.group(0))
        except ValueError:
            raise AIServiceError("The AI did not return a usable answer. Try rephrasing.")
    if not isinstance(data, dict):
        raise AIServiceError("The AI did not return a usable answer. Try rephrasing.")
    return data


def parse_local_filters(question):
    """Best-effort rule-based parsing when OpenAI is unavailable."""
    text = re.sub(r"\s+", " ", (question or "").strip())
    lower = text.lower()
    result = {}

    above_field = re.search(
        r"(marks?|scores?|attendance|fees?)\s*(?:above|over|greater(?:\s+than)?|more(?:\s+than)?|>|>=)\s*(\d+(?:\.\d+)?)",
        lower,
    )
    below_field = re.search(
        r"(marks?|scores?|attendance)\s*(?:below|under|less(?:\s+than)?|<|<=)\s*(\d+(?:\.\d+)?)",
        lower,
    )
    number_after = re.search(
        r"(?:above|over|greater(?:\s+than)?|more(?:\s+than)?|>|>=)\s*(\d+(?:\.\d+)?)",
        lower,
    )
    number_after_below = re.search(
        r"(?:below|under|less(?:\s+than)?|<|<=)\s*(\d+(?:\.\d+)?)",
        lower,
    )

    if above_field:
        field, value = above_field.group(1), above_field.group(2)
        key = "attendance_gt" if "attendance" in field else "marks_gt"
        result[key] = float(value)
    elif below_field:
        field, value = below_field.group(1), below_field.group(2)
        key = "attendance_lt" if "attendance" in field else "marks_lt"
        result[key] = float(value)
    elif number_after:
        value = number_after.group(1)
        key = "attendance_gt" if "attendance" in lower else "marks_gt"
        result[key] = float(value)
    elif number_after_below:
        value = number_after_below.group(1)
        key = "attendance_lt" if "attendance" in lower else "marks_lt"
        result[key] = float(value)

    if re.search(r"\b(pending|unpaid|not\s+paid|due)\b", lower):
        result["fees_paid"] = False
    elif re.search(r"\b(paid|fees?\s+cleared|fees?\s+complete)\b", lower):
        result["fees_paid"] = True

    department_match = re.search(
        r"\b(cse|ece|eee|it|me|mechanical|civil|design|science|arts|commerce)\b",
        lower,
    )
    if department_match:
        result["department"] = department_match.group(1).upper()

    class_match = re.search(r"\b(?:class|section)\s*[:=-]?\s*([a-z0-9 -]{1,40}?)(?:\s+(?:with|and|where)|$)", lower)
    if class_match:
        value = re.sub(r"\b(?:from|of)\b", "", class_match.group(1)).strip()
        if value:
            result["class_name"] = value[:40]

    roll_match = re.search(r"\b(?:roll(?:\s+number)?|enrollment(?:\s+number)?|registration)\s*[:=-]?\s*([a-z0-9-]+)", lower)
    if roll_match:
        result["roll_number"] = roll_match.group(1)[:30]

    name_match = re.search(
        r"\b(?:find|search\s+for|show)\s+(?:the\s+)?(?:person\s+)?(?:named\s+)?([a-z][a-z.' -]{1,80}?)(?=\s+(?:in|with|from|where|who|having|whose|above|below|over|under)\b|[,.?!]|$)",
        lower,
    )
    if name_match:
        name = re.sub(r"\s+", " ", name_match.group(1)).strip(" .")
        if name and name not in {"student", "students", "person", "people"}:
            result["name"] = name[:120]

    limit_match = re.search(r"\b(?:top|first|limit)\s+(\d+)\b", lower)
    if limit_match:
        result["limit"] = int(limit_match.group(1))

    format_match = re.search(r"\b(xlsx|excel|docx|word|pdf)\b", lower)
    if format_match:
        found = format_match.group(1)
        result["export_format"] = "xlsx" if found == "excel" else ("docx" if found == "word" else found)

    return result


def validate_filters(raw):
    """Returns (clean_filters, warnings). Unknown keys and bad values are dropped."""
    max_results = getattr(settings, "AI_MAX_RESULTS", 200)
    default_limit = getattr(settings, "AI_DEFAULT_LIMIT", 50)
    clean, warnings = {}, []

    for key, value in raw.items():
        if value is None or value == "":
            continue
        if key in TEXT_KEYS:
            if isinstance(value, (str, int)) and not isinstance(value, bool):
                text = str(value).strip()[: TEXT_KEYS[key]]
                if text:
                    clean[key] = text
                    continue
            warnings.append(f"Ignored invalid value for '{key}'.")
        elif key in NUMBER_KEYS:
            try:
                if isinstance(value, bool):
                    raise ValueError
                number = float(value)
            except (TypeError, ValueError):
                warnings.append(f"Ignored non-numeric value for '{key}'.")
                continue
            if not 0 <= number <= 100:
                warnings.append(f"Ignored out-of-range value for '{key}' (must be 0-100).")
                continue
            clean[key] = number
        elif key == "fees_paid":
            if isinstance(value, bool):
                clean[key] = value
            elif isinstance(value, str) and value.strip().lower() in ("true", "false"):
                clean[key] = value.strip().lower() == "true"
            else:
                warnings.append("Ignored invalid value for 'fees_paid'.")
        elif key == "limit":
            try:
                if isinstance(value, bool):
                    raise ValueError
                clean[key] = max(1, min(int(float(value)), max_results))
            except (TypeError, ValueError):
                warnings.append("Ignored invalid value for 'limit'.")
        elif key == "export_format":
            if isinstance(value, str) and value.strip().lower() in EXPORT_FORMATS:
                clean[key] = value.strip().lower()
        else:
            warnings.append(f"Ignored unsupported filter '{key}'.")

    clean.setdefault("limit", min(default_limit, max_results))
    return clean, warnings