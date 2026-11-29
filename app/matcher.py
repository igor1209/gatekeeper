"""Detecta a palavra-chave ignorando maiúsculas, minúsculas e acentos."""
import unicodedata


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    no_marks = "".join(c for c in decomposed if not unicodedata.combining(c))
    return no_marks.casefold()


def contains_keyword(comment: str, keyword: str) -> bool:
    return normalize(keyword) in normalize(comment)
