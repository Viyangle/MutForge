from urllib.parse import quote_plus

from params import normalize


def build_query(params: list[tuple[str, str | None]]) -> str:
    return "&".join(f"{key}={quote_plus(value)}" for key, value in normalize(params))
