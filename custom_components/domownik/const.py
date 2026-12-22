"""Stałe integracji Domownik AI."""

from __future__ import annotations

DOMAIN = "domownik"
VERSION = "0.1.0"

CONF_AGENT = "agent"
CONF_NAME = "name"
CONF_PERSONA = "persona"
CONF_PERSONA_CUSTOM = "persona_custom"
CONF_HUMOR = "humor"
CONF_NOTIFY = "notify_service"
CONF_TTS = "tts_entity"
CONF_SPEAKER = "media_player"
CONF_PROACTIVE = "proactive"
CONF_AUTONOMY = "autonomy"
CONF_QUIET_START = "quiet_start"
CONF_QUIET_END = "quiet_end"

PERSONA_KUMPEL = "kumpel"
PERSONA_LOKAJ = "lokaj"
PERSONA_KONKRET = "konkretny"
PERSONA_WLASNY = "wlasny"
PERSONAS = [PERSONA_KUMPEL, PERSONA_LOKAJ, PERSONA_KONKRET, PERSONA_WLASNY]

HUMOR_LEVELS = ["brak", "troche", "duzo"]

AUTONOMY_ASK = "tylko_proponuje"
AUTONOMY_LIGHTS = "swiatla_rolety"
AUTONOMY_LEVELS = [AUTONOMY_ASK, AUTONOMY_LIGHTS]

DEFAULTS = {
    CONF_NAME: "Domownik",
    CONF_PERSONA: PERSONA_KUMPEL,
    CONF_PERSONA_CUSTOM: "",
    CONF_HUMOR: "troche",
    CONF_NOTIFY: "",
    CONF_TTS: "",
    CONF_SPEAKER: "",
    CONF_PROACTIVE: True,
    CONF_AUTONOMY: AUTONOMY_ASK,
    CONF_QUIET_START: "22:30:00",
    CONF_QUIET_END: "07:00:00",
}

# Domeny, w których szukamy nawyków. Celowo mało: analiza ma być lekka.
HABIT_DOMAINS = ("light", "cover", "switch", "fan")
HABIT_DAYS = 14
HABIT_MIN_DAYS = 5
HABIT_WINDOW_MIN = 40
HABIT_MAX_ENTITIES = 150

PROACTIVE_INTERVAL_MIN = 5
PROACTIVE_COOLDOWN_H = 3

STORAGE_VERSION = 1
SIGNAL_UPDATED = f"{DOMAIN}_updated"
ACTION_PREFIX = "DOMOWNIK_"
