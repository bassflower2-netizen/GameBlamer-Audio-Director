"""User-visible exception leaves; never print authorization codes or tokens."""
import re

# Credentials can be present in URLs, HTTP response bodies or exception strings.
_URL = re.compile(r"https?://[^\s<>\"']+", re.I)
_TOKEN = re.compile(r"(?i)(bearer\s+|(?:access_token|refresh_token|id_token|client_secret|authorization_code|code_verifier|api[_-]?key)\s*[:=]\s*[\"']?)[^\s,;\"'}]+")


def safe_message(exc):
    text = str(exc)
    text = _URL.sub("[URL ausgeblendet]", text)
    text = _TOKEN.sub(r"\1[ausgeblendet]", text)
    # OAuth SDK exceptions can embed raw response bodies: preserve a useful
    # class and status, but do not reveal an unstructured JSON payload.
    if "{" in text:
        text = text.split("{", 1)[0].rstrip()
    return f"{type(exc).__name__}: {text[:500] or '(keine Details)'}"


def explain_exception(exc):
    result = []
    visited = set()

    def visit(error):
        if id(error) in visited:
            return
        visited.add(id(error))
        children = getattr(error, "exceptions", ())
        if children:
            for child in children:
                visit(child)
        else:
            result.append(safe_message(error))
            cause = getattr(error, "__cause__", None)
            if cause:
                visit(cause)
    visit(exc)
    return result
