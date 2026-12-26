from __future__ import annotations


def should_allow_capture(
    *,
    capture_kind: str,
    foreground_app_name: str | None,
    whitelist: list[str] | None,
) -> bool:
    if capture_kind == "manual":
        return True

    normalized_whitelist = {item.strip().lower() for item in (whitelist or []) if item.strip()}
    if not normalized_whitelist:
        return True

    if not foreground_app_name:
        return False

    return foreground_app_name.strip().lower() in normalized_whitelist
