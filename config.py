# -*- coding: utf-8 -*-
"""User configuration loading (stdlib only).

Settings live in `config.json` next to this file (copy config.example.json).
The file is gitignored: screening rules are personal settings, not code.
Keys starting with '_' in the JSON are treated as documentation and dropped.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / 'config.json'

KNOWN_KEYS = ('target_city', 'japanese_level', 'max_required_years',
              'relevant_years', 'own_skills', 'target_roles',
              'display_name', 'email', 'phone', 'preferred_language',
              # V4.0.0 hard gates + keyword rule builder. 'user_rules' is a
              # list of {'pattern','action','enabled','note'} dicts that
              # screen.py injects into the profile as '_user_rules'.
              'english_level', 'chinese_level', 'min_salary', 'work_style',
              'user_rules')


def config_exists():
    return CONFIG_PATH.exists()


def load_config():
    """Return the user's config dict ({} when no config.json exists)."""
    if not CONFIG_PATH.exists():
        return {}
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if k in KNOWN_KEYS}
