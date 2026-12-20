def clean(v: str, cap: int) -> str:
    return " ".join((v or "").split())[:cap]
