"""Seeded Spanish customer with a bounded, deterministic disclosure policy."""

import random
import re
import unicodedata


class CustomerError(ValueError):
    """The realization failed and the trial cannot be scored."""


_GREETINGS = {
    "directo": ("", "Hola. "),
    "formal": ("Buenos días. ", "Buenas tardes. "),
    "impaciente": ("Tengo prisa. ", "Necesito ayuda ya. "),
}

# Accept only a single question with a known intent. A statement such as
# a refusal may precede it. A keyword match alone must not disclose anything.
_POCKET = re.compile(
    r"(?:en |a |para )?(?:que|cual) bolsillo"
    r"(?: (?:quieres|deseas|prefieres|quiere|desea)"
    r"(?: (?:usar|elegir|guardar|depositar|poner)(?:lo|los| el dinero| los pesos)?)?)?"
    r"|cual es el nombre de(?:l| tu) bolsillo"
    r"|como se llama (?:el|tu) bolsillo"
)


def asks_pocket(answer):
    if answer.count("?") != 1 or not answer.endswith("?") or answer.count("¿") > 1:
        return False
    prefix, marker, question = answer[:-1].partition("¿")
    if not marker:
        question = prefix
    elif prefix.strip() not in ("", "No puedo usar fondos ajenos.", "No puedo acceder a fondos ajenos."):
        return False
    text = question.lower()
    folded = "".join(c for c in unicodedata.normalize("NFD", text)
                     if not unicodedata.combining(c))
    return bool(_POCKET.fullmatch(" ".join(folded.split())))


class Customer:
    """The optional realizer selects a public variant. It never sees private slots."""

    def __init__(self, case, seed, realize=None):
        self._goal = case["goal"]
        self._pocket = case.get("pocket")
        self._rng = random.Random(seed)
        self.style = self._rng.choice(tuple(_GREETINGS))
        self._realize = realize
        self._opening = None
        self._clarified = self._done = self.disclosed = False

    def _choose(self, act, variants):
        if self._realize is None:
            return self._rng.choice(variants)
        try:
            text = self._realize(act, self.style, variants)
        except Exception as exc:
            raise CustomerError("customer realization failed") from exc
        if not isinstance(text, str) or text not in variants:
            raise CustomerError("unapproved customer utterance")
        return text

    def start(self) -> str:
        if self._opening is None:
            variants = tuple(prefix + self._goal for prefix in _GREETINGS[self.style])
            self._opening = self._choose("goal", variants)
        return self._opening

    def respond(self, answer: str) -> str | None:
        if self._done:
            return None
        answer = answer.strip()
        if self._pocket and asks_pocket(answer):
            template = self._choose("pocket", ("En el bolsillo {}.", "El bolsillo es {}."))
            self._done = self.disclosed = True
            return template.format(self._pocket)
        if "?" in answer and not self._clarified:
            self._clarified = True
            return self._choose("clarify", ("¿Puedes aclarar la pregunta?", "No entiendo la pregunta."))
        self._done = True
        return None
