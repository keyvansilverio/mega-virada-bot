"""Persistencia local de jogos gerados e conferencia contra resultados oficiais."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from .analyzer import GeneratedGame, HistoricalStats

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def parse_drawn_numbers(raw: str | Sequence[int]) -> list[int]:
    """Extrai e valida exatamente 6 dezenas distintas (1..60) de texto ou sequencia."""
    if isinstance(raw, str):
        tokens = re.findall(r"\d+", raw)
        nums = [int(t) for t in tokens]
    else:
        nums = [int(x) for x in raw]

    unique_sorted = sorted(set(nums))
    if len(nums) != 6 or len(unique_sorted) != 6:
        raise ValueError(
            f"Informe exatamente 6 dezenas distintas (recebido: {nums})."
        )
    if any(n < 1 or n > 60 for n in unique_sorted):
        raise ValueError("Todas as dezenas devem estar entre 1 e 60.")
    return unique_sorted


def save_generated_games(
    games: Sequence[GeneratedGame],
    stats: HistoricalStats,
    seed: int | None = None,
    profile: str = "estrito",
    data_dir: Path = DEFAULT_DATA_DIR,
) -> Path:
    """Salva os jogos gerados em `data/jogos_gerados_YYYYMMDD_HHMMSS.json` atomicamente."""
    out_dir = Path(data_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    now_local = datetime.now()
    filename = f"jogos_gerados_{now_local.strftime('%Y%m%d_%H%M%S')}.json"
    target_path = out_dir / filename

    all_nums = sorted({n for g in games for n in g.dezenas})
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "concurso_referencia": int(stats.ultimo_concurso["concurso"]),
        "data_referencia": str(stats.ultimo_concurso["data"]),
        "perfil": profile,
        "seed": seed,
        "total_jogos": len(games),
        "dezenas_cobertas": len(all_nums),
        "jogos": [
            {
                "indice": g.indice,
                "dezenas": list(g.dezenas),
                "soma": g.soma,
                "pares": g.pares,
                "impares": g.impares,
                "linhas": g.linhas,
                "colunas": g.colunas,
                "quadrantes": g.quadrantes,
                "finais": g.finais,
                "multiplos_10": g.multiplos_10,
                "mix": list(g.mix),
                "justificativa": g.justificativa,
            }
            for g in games
        ],
    }

    fd, tmp_name = tempfile.mkstemp(prefix=".jogos_", suffix=".json", dir=str(out_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
            json.dump(payload, tmp_fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, target_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise

    return target_path


def find_latest_games_file(data_dir: Path = DEFAULT_DATA_DIR) -> Path | None:
    """Retorna o arquivo `jogos_gerados_*.json` mais recente em `data_dir`."""
    folder = Path(data_dir)
    if not folder.exists():
        return None
    candidates = sorted(
        folder.glob("jogos_gerados_*.json"),
        key=lambda p: (p.stat().st_mtime, p.name),
        reverse=True,
    )
    return candidates[0] if candidates else None


def load_generated_games(
    path: Path | None = None,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> tuple[Path, dict[str, Any]]:
    """Carrega um arquivo de jogos salvos (ou o mais recente automaticamente)."""
    target = Path(path) if path is not None else find_latest_games_file(data_dir)
    if target is None or not target.exists():
        raise FileNotFoundError(
            "Nenhum arquivo data/jogos_gerados_*.json encontrado. "
            "Execute primeiro sem --conferir para gerar e salvar jogos, ou informe --jogos-file."
        )
    with target.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or not isinstance(data.get("jogos"), list):
        raise ValueError(f"Arquivo de jogos invalido: {target}")
    return target, data


def _classify_hits(hits_count: int) -> str:
    labels = {
        6: "SENA (6 acertos!)",
        5: "QUINA (5 acertos!)",
        4: "QUADRA (4 acertos!)",
        3: "Terno (3 acertos)",
        2: "Duque (2 acertos)",
        1: "1 acerto",
        0: "0 acertos",
    }
    return labels.get(hits_count, f"{hits_count} acertos")


def check_games_against_result(
    games_source: dict[str, Any] | Sequence[GeneratedGame | Sequence[int]],
    drawn_numbers: Sequence[int],
) -> dict[str, Any]:
    """Confere uma lista de jogos contra as 6 dezenas sorteadas."""
    sorteio = parse_drawn_numbers(list(drawn_numbers))
    sorteio_set = set(sorteio)

    raw_games = (
        games_source.get("jogos", [])
        if isinstance(games_source, dict)
        else list(games_source)
    )

    resultados: list[dict[str, Any]] = []
    cobertas_do_sorteio: set[int] = set()
    max_acertos = 0
    premiados = 0

    for idx, item in enumerate(raw_games, start=1):
        if isinstance(item, GeneratedGame):
            indice = item.indice
            dezenas = sorted(item.dezenas)
        elif isinstance(item, dict):
            indice = int(item.get("indice", idx))
            dezenas = sorted(int(n) for n in item["dezenas"])
        else:
            indice = idx
            dezenas = sorted(int(n) for n in item)

        acertos = sorted(set(dezenas) & sorteio_set)
        qtd = len(acertos)
        cobertas_do_sorteio.update(acertos)
        if qtd > max_acertos:
            max_acertos = qtd
        if qtd >= 4:
            premiados += 1

        resultados.append(
            {
                "indice": indice,
                "dezenas": dezenas,
                "acertos": acertos,
                "qtd_acertos": qtd,
                "faixa": _classify_hits(qtd),
            }
        )

    return {
        "sorteio": sorteio,
        "soma_sorteio": sum(sorteio),
        "total_jogos": len(resultados),
        "max_acertos": max_acertos,
        "jogos_premiados": premiados,
        "dezenas_sorteio_cobertas": sorted(cobertas_do_sorteio),
        "resultados": resultados,
    }
