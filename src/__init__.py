"""Pacote principal do mega-virada-bot."""

from .analyzer import (
    GeneratedGame,
    HistoricalStats,
    analyze_history,
    generate_games,
    validate_game,
)
from .fetcher import fetch_history, get_virada_draws, load_cached_history

__all__ = [
    "GeneratedGame",
    "HistoricalStats",
    "analyze_history",
    "fetch_history",
    "generate_games",
    "get_virada_draws",
    "load_cached_history",
    "validate_game",
]
