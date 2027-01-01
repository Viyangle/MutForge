def normalize(params: list[tuple[str, str | None]]) -> list[tuple[str, str]]:
    values = {key: value for key, value in params if value}
    return list(values.items())
