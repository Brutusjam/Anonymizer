"""Named Entity Recognition (FR-13) mit spaCy, lokal und offline."""
from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=2)
def _modell(name: str):
    import spacy

    # nur Tokenizer + NER: deutlich schneller, Parser/Lemmatizer werden nicht gebraucht
    return spacy.load(name, exclude=["parser", "lemmatizer", "morphologizer", "attribute_ruler",
                                     "tagger", "senter"])


def verfuegbar(name: str) -> bool:
    try:
        _modell(name)
        return True
    except Exception:
        return False


def personen(texte: list[str], name: str) -> list[list[tuple[int, int]]]:
    """Pro Text die Spannen der erkannten Personen (Label PER)."""
    nlp = _modell(name)
    out = []
    for doc in nlp.pipe(texte, batch_size=64):
        out.append([(e.start_char, e.end_char) for e in doc.ents if e.label_ == "PER"])
    return out
