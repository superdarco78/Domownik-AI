"""Dusza Domownika – własny silnik decyzji, niezależny od Home Assistanta.

Model językowy (Claude, Gemini, Ollama…) tylko UBIERA w słowa to, co
silnik postanowił. Decyzje: kiedy mówić, kiedy milczeć, co zrobić samemu,
o co zapytać, czego się nauczyć – zapadają tutaj, w kodzie, przewidywalnie.
"""
from .silnik import Dusza, Zdarzenie, Zamiar  # noqa: F401
