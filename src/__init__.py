"""Pacote principal do mega-virada-bot."""

from .analyzer import (
    VALID_PROFILES,
    GeneratedGame,
    HistoricalStats,
    analyze_history,
    compute_backtest_insights,
    generate_games,
    validate_game,
)
from .fetcher import fetch_history, get_virada_draws, load_cached_history
from .storage import (
    check_games_against_result,
    find_latest_games_file,
    load_generated_games,
    parse_drawn_numbers,
    save_generated_games,
)

__all__ = [
    "GeneratedGame",
    "HistoricalStats",
    "VALID_PROFILES",
    "analyze_history",
    "check_games_against_result",
    "compute_backtest_insights",
    "fetch_history",
    "find_latest_games_file",
    "generate_games",
    "get_virada_draws",
    "load_cached_history",
    "load_generated_games",
    "parse_drawn_numbers",
    "save_generated_games",
    "validate_game",
]
