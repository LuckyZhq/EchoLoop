"""Presentation-only phone mapping for learner and strict IPA views."""


def display_phone(phone: dict, display_mode: str = "learner") -> str:
    value = str(phone.get("ipa") or "")
    tag = phone.get("tag")
    if tag == "glide":
        if display_mode == "ipa":
            return value
        return "(y)" if value == "j" else "(w)"
    if tag == "unreleased":
        return value + "̚" if display_mode == "ipa" else value
    if display_mode == "ipa":
        return value
    return {"ɾ": "d", "ɹ": "r", "ɡ": "g"}.get(value, value.replace("ː", ":"))


def format_phones(phones: list[dict], display_mode: str = "learner") -> str:
    return "".join(display_phone(phone, display_mode) for phone in phones if not phone.get("hidden"))
