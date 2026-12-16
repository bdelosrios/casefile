"""Everything a person reads comes from a locale file, never from a literal
in code. There is one file per language; the language of a request is the one
the person chose (the ``lang`` cookie, the same in every service of the
demonstration), and the default of the installation otherwise."""
import json
import os
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

FILES = {"es": "es-CL", "en": "en"}
TAGS = {"es": "es-CL", "en": "en"}
COOKIE = "lang"
_current: ContextVar[str | None] = ContextVar("language", default=None)


def default() -> str:
    """The language when the person has not chosen: English in the
    demonstration, whatever DEFAULT_LANGUAGE says in an installation."""
    value = os.environ.get("DEFAULT_LANGUAGE", "en")
    return value if value in FILES else "en"


@lru_cache
def _strings(lang: str) -> dict:
    return json.loads((Path(__file__).resolve().parent.parent / "locale" / f"{FILES[lang]}.json")
                      .read_text("utf-8"))


def language() -> str:
    return _current.get() or default()


def t(key: str, **values) -> str:
    return _strings(language()).get(key, key).format(**values)


class LanguageMiddleware:
    """Sets the language of the request from the person's choice."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        chosen = request.COOKIES.get(COOKIE)
        token = _current.set(chosen if chosen in FILES else default())
        try:
            return self.get_response(request)
        finally:
            _current.reset(token)


class Refused(Exception):
    """A rule of the domain said no. ``code`` is stable; the message is in the language of the request."""

    def __init__(self, code: str, status: int = 400, detail: str = ""):
        super().__init__(code)
        self.code, self.status, self.detail = code, status, detail

    @property
    def message(self):
        return t(self.code)


def context(request) -> dict:
    """Templates read their strings from the same file: {{ T.key }}."""
    return {"T": _strings(language()), "LANG": language(), "LANG_TAG": TAGS[language()]}
