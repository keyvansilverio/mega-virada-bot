"""Motor estatistico e gerador combinatorio de jogos para Mega-Sena / Mega da Virada."""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

MIN_SUM = 150
MAX_SUM = 220
TOTAL_NUMBERS = 60
NUMBERS_PER_GAME = 6

# Perfis estratificados (quentes, frias, intermediarias) somando 6 dezenas por jogo.
MIX_PROFILES: tuple[tuple[int, int, int], ...] = (
    (2, 2, 2),
    (3, 1, 2),
    (2, 2, 2),
    (2, 1, 3),
    (3, 2, 1),
    (1, 2, 3),
    (2, 2, 2),
)


@dataclass
class HistoricalStats:
    """Resumo estatistico consolidado do historico da Mega-Sena e Mega da Virada."""

    total_concursos: int
    ultimo_concurso: dict[str, Any]
    ultimos_sorteios: list[dict[str, Any]]
    total_virada: int
    sorteios_virada: list[dict[str, Any]]
    tabela_dezenas: pd.DataFrame
    mais_frequentes_geral: list[tuple[int, int]]
    mais_atrasadas: list[tuple[int, int]]
    mais_frequentes_virada: list[tuple[int, int]]
    quentes: set[int]
    frias: set[int]
    intermediarias: set[int]
    soma_media_historica: float
    soma_mediana_historica: float
    percentual_soma_150_220: float
    combinacoes_historicas: set[tuple[int, ...]]


@dataclass
class GeneratedGame:
    """Representa um jogo sugerido de 6 dezenas com metricas e justificativa."""

    indice: int
    dezenas: list[int]
    soma: int
    pares: int
    impares: int
    linhas: dict[int, int]
    colunas: dict[int, int]
    quadrantes: dict[str, int]
    finais: dict[int, int]
    multiplos_10: int
    mix: tuple[int, int, int]  # (quentes, frias, intermediarias)
    justificativa: str


def _volante_row(dezena: int) -> int:
    """Retorna a linha do volante (1 a 6) para a dezena (1 a 60)."""
    return (dezena - 1) // 10 + 1


def _volante_col(dezena: int) -> int:
    """Retorna a coluna do volante (1 a 10) para a dezena (1 a 60)."""
    return (dezena - 1) % 10 + 1


def _volante_quadrant(dezena: int) -> str:
    """Mapeia a dezena para um dos 4 quadrantes do volante 6x10 (Q1..Q4)."""
    row = _volante_row(dezena)
    col = _volante_col(dezena)
    if row <= 3 and col <= 5:
        return "Q1"
    if row <= 3 and col >= 6:
        return "Q2"
    if row >= 4 and col <= 5:
        return "Q3"
    return "Q4"


def _has_consecutive_triple(dezenas_sorted: list[int]) -> bool:
    """Verifica se ha 3 ou mais numeros consecutivos na combinacao ordenada."""
    return any(
        dezenas_sorted[i + 1] == dezenas_sorted[i] + 1
        and dezenas_sorted[i + 2] == dezenas_sorted[i] + 2
        for i in range(len(dezenas_sorted) - 2)
    )


def analyze_history(history: list[dict[str, Any]]) -> HistoricalStats:
    """Calcula frequencias gerais, atrasos, estatisticas da Virada e faixas Q/F/I."""
    if not history:
        raise ValueError("Historico de concursos vazio; nao e possivel calcular estatisticas.")

    ordered = sorted(history, key=lambda d: int(d["concurso"]))
    total_concursos = len(ordered)

    freq_geral = np.zeros(TOTAL_NUMBERS + 1, dtype=int)
    freq_virada = np.zeros(TOTAL_NUMBERS + 1, dtype=int)
    last_seen_idx = np.full(TOTAL_NUMBERS + 1, -1, dtype=int)

    sums = np.empty(total_concursos, dtype=int)
    combinacoes_historicas: set[tuple[int, ...]] = set()
    sorteios_virada_asc: list[dict[str, Any]] = []

    for idx, draw in enumerate(ordered):
        dezenas = sorted(int(n) for n in draw["dezenas"])
        combinacoes_historicas.add(tuple(dezenas))
        sums[idx] = sum(dezenas)

        is_virada = bool(draw.get("mega_da_virada"))
        if is_virada:
            sorteios_virada_asc.append(draw)

        for n in dezenas:
            freq_geral[n] += 1
            last_seen_idx[n] = idx
            if is_virada:
                freq_virada[n] += 1

    latest_idx = total_concursos - 1
    atrasos = np.array(
        [
            (latest_idx - last_seen_idx[n]) if last_seen_idx[n] >= 0 else total_concursos
            for n in range(1, TOTAL_NUMBERS + 1)
        ],
        dtype=int,
    )
    fg = freq_geral[1:]
    fv = freq_virada[1:]

    # Escore composto de "quentes" combinando ocorrencia geral (70%) e Mega da Virada (30%).
    fg_norm = (fg - fg.min()) / max(1, int(fg.max() - fg.min()))
    fv_norm = (fv - fv.min()) / max(1, int(fv.max() - fv.min()))
    hot_score = 0.70 * fg_norm + 0.30 * fv_norm

    df = pd.DataFrame(
        {
            "dezena": np.arange(1, TOTAL_NUMBERS + 1, dtype=int),
            "frequencia_geral": fg,
            "percentual_geral": np.round((fg / total_concursos) * 100.0, 2),
            "atraso": atrasos,
            "frequencia_virada": fv,
            "hot_score": hot_score,
        }
    )

    # Particao estritamente disjunta 20 / 20 / 20 entre quentes, frias e intermediarias.
    ranked_hot = df.sort_values(
        by=["hot_score", "frequencia_geral", "frequencia_virada", "dezena"],
        ascending=[False, False, False, True],
    )
    quentes = set(int(x) for x in ranked_hot.head(20)["dezena"].tolist())

    restantes = df[~df["dezena"].isin(quentes)].sort_values(
        by=["atraso", "frequencia_geral", "dezena"],
        ascending=[False, True, True],
    )
    frias = set(int(x) for x in restantes.head(20)["dezena"].tolist())
    intermediarias = set(range(1, TOTAL_NUMBERS + 1)) - quentes - frias

    def _label(n: int) -> str:
        if n in quentes:
            return "Quente"
        if n in frias:
            return "Fria"
        return "Intermediaria"

    df["categoria"] = df["dezena"].map(_label)
    df = df.drop(columns=["hot_score"])

    mais_frequentes_geral = [
        (int(row.dezena), int(row.frequencia_geral))
        for row in df.sort_values(by=["frequencia_geral", "dezena"], ascending=[False, True]).itertuples()
    ]
    mais_atrasadas = [
        (int(row.dezena), int(row.atraso))
        for row in df.sort_values(by=["atraso", "dezena"], ascending=[False, True]).itertuples()
    ]
    mais_frequentes_virada = [
        (int(row.dezena), int(row.frequencia_virada))
        for row in df.sort_values(
            by=["frequencia_virada", "frequencia_geral", "dezena"],
            ascending=[False, False, True],
        ).itertuples()
    ]

    in_range_pct = float(np.mean((sums >= MIN_SUM) & (sums <= MAX_SUM)) * 100.0)

    return HistoricalStats(
        total_concursos=total_concursos,
        ultimo_concurso=ordered[-1],
        ultimos_sorteios=list(reversed(ordered[-5:])),
        total_virada=len(sorteios_virada_asc),
        sorteios_virada=list(reversed(sorteios_virada_asc)),
        tabela_dezenas=df,
        mais_frequentes_geral=mais_frequentes_geral,
        mais_atrasadas=mais_atrasadas,
        mais_frequentes_virada=mais_frequentes_virada,
        quentes=quentes,
        frias=frias,
        intermediarias=intermediarias,
        soma_media_historica=float(np.mean(sums)),
        soma_mediana_historica=float(np.median(sums)),
        percentual_soma_150_220=in_range_pct,
        combinacoes_historicas=combinacoes_historicas,
    )


def validate_game(dezenas: list[int], stats: HistoricalStats) -> tuple[bool, list[str]]:
    """Valida um jogo contra todos os filtros combinatorios e historicos exigidos."""
    reasons: list[str] = []

    if len(dezenas) != NUMBERS_PER_GAME or len(set(dezenas)) != NUMBERS_PER_GAME:
        reasons.append("O jogo deve conter exatamente 6 dezenas distintas.")
        return False, reasons

    if any(not isinstance(n, int) or n < 1 or n > TOTAL_NUMBERS for n in dezenas):
        reasons.append("Todas as dezenas devem estar entre 1 e 60.")
        return False, reasons

    ordered = sorted(dezenas)

    if tuple(ordered) in stats.combinacoes_historicas:
        reasons.append("Combinacao ja sorteada anteriormente na historia da Mega-Sena.")

    pares = sum(1 for n in ordered if n % 2 == 0)
    if pares not in (2, 3, 4):
        reasons.append(f"Equilibrio par/impar fora do permitido ({pares}P/{6 - pares}I).")

    soma = sum(ordered)
    if not (MIN_SUM <= soma <= MAX_SUM):
        reasons.append(f"Soma {soma} fora da faixa ideal ({MIN_SUM}..{MAX_SUM}).")

    row_counts = Counter(_volante_row(n) for n in ordered)
    if max(row_counts.values()) > 2:
        reasons.append("Mais de 2 dezenas na mesma linha do volante.")

    col_counts = Counter(_volante_col(n) for n in ordered)
    if max(col_counts.values()) > 2:
        reasons.append("Mais de 2 dezenas na mesma coluna do volante.")

    quad_counts = Counter(_volante_quadrant(n) for n in ordered)
    if len(quad_counts) < 3 or max(quad_counts.values()) > 3:
        reasons.append("Distribuicao insuficiente entre os quadrantes do volante.")

    if _has_consecutive_triple(ordered):
        reasons.append("Contem sequencia de 3 ou mais numeros consecutivos.")

    final_counts = Counter(n % 10 for n in ordered)
    if max(final_counts.values()) > 2 or len(final_counts) < 5:
        reasons.append("Concentracao excessiva de digitos finais repetidos.")

    multiplos_10 = sum(1 for n in ordered if n % 10 == 0)
    if multiplos_10 > 1:
        reasons.append(f"Excesso de multiplos de 10 ({multiplos_10}).")

    q_count = sum(1 for n in ordered if n in stats.quentes)
    f_count = sum(1 for n in ordered if n in stats.frias)
    m_count = sum(1 for n in ordered if n in stats.intermediarias)
    if q_count < 1 or f_count < 1 or m_count < 1 or max(q_count, f_count, m_count) > 3:
        reasons.append(f"Mix estatistico Q/F/I desbalanceado ({q_count}/{f_count}/{m_count}).")

    return len(reasons) == 0, reasons


def _weighted_sample_without_replacement(
    pool: list[int],
    weights: list[float],
    k: int,
    rng: random.Random,
) -> list[int]:
    """Amostragem ponderada sem reposicao para montar candidatos por faixa."""
    available = list(pool)
    avail_weights = list(weights)
    chosen: list[int] = []
    for _ in range(k):
        pick = rng.choices(available, weights=avail_weights, k=1)[0]
        idx = available.index(pick)
        chosen.append(pick)
        available.pop(idx)
        avail_weights.pop(idx)
    return chosen


def _build_justificativa(
    dezenas: list[int],
    soma: int,
    pares: int,
    impares: int,
    linhas: dict[int, int],
    colunas: dict[int, int],
    quadrantes: dict[str, int],
    finais: dict[int, int],
    multiplos_10: int,
    mix: tuple[int, int, int],
) -> str:
    """Gera justificativa objetiva em portugues explicando o equilibrio do jogo."""
    q, f, m = mix
    quad_resumo = ", ".join(f"{k}:{quadrantes[k]}" for k in sorted(quadrantes))
    return (
        f"Soma {soma} na faixa historica ({MIN_SUM}-{MAX_SUM}); "
        f"{pares}P/{impares}I; "
        f"espalhado em {len(linhas)} linhas, {len(colunas)} colunas e {len(quadrantes)} quadrantes ({quad_resumo}); "
        f"{len(finais)} finais distintos (mult.10={multiplos_10}); "
        f"sem triplas consecutivas; mix {q}Q/{f}F/{m}I."
    )


def generate_games(
    stats: HistoricalStats,
    num_games: int = 7,
    seed: int | None = None,
) -> list[GeneratedGame]:
    """Gera `num_games` jogos de 6 dezenas obedecendo a todos os filtros combinatorios."""
    if num_games <= 0:
        return []

    rng = random.Random(seed)
    df = stats.tabela_dezenas.set_index("dezena")

    q_pool = sorted(stats.quentes)
    f_pool = sorted(stats.frias)
    m_pool = sorted(stats.intermediarias)

    max_fg = max(1, int(df["frequencia_geral"].max()))
    max_fv = max(1, int(df["frequencia_virada"].max()))
    max_atr = max(1, int(df["atraso"].max()))

    q_weights = [
        1.0
        + 1.5 * (float(df.loc[n, "frequencia_geral"]) / max_fg)
        + 1.2 * (float(df.loc[n, "frequencia_virada"]) / max_fv)
        for n in q_pool
    ]
    f_weights = [
        1.0
        + 1.5 * (float(df.loc[n, "atraso"]) / max_atr)
        + 0.6 * (float(df.loc[n, "frequencia_virada"]) / max_fv)
        for n in f_pool
    ]
    m_weights = [
        1.0
        + 0.8 * (float(df.loc[n, "frequencia_geral"]) / max_fg)
        + 0.6 * (float(df.loc[n, "atraso"]) / max_atr)
        + 0.6 * (float(df.loc[n, "frequencia_virada"]) / max_fv)
        for n in m_pool
    ]

    selected_sets: list[set[int]] = []
    generated: list[GeneratedGame] = []

    for idx in range(num_games):
        profile = MIX_PROFILES[idx % len(MIX_PROFILES)]
        q_target, f_target, m_target = profile
        max_overlap = 2 if num_games <= 10 else 3

        chosen: list[int] | None = None
        fallback_candidate: list[int] | None = None

        for attempt in range(15000):
            cand = sorted(
                _weighted_sample_without_replacement(q_pool, q_weights, q_target, rng)
                + _weighted_sample_without_replacement(f_pool, f_weights, f_target, rng)
                + _weighted_sample_without_replacement(m_pool, m_weights, m_target, rng)
            )
            ok, _ = validate_game(cand, stats)
            if not ok:
                continue

            cand_set = set(cand)
            if any(cand_set == prev for prev in selected_sets):
                continue

            # Na maior parte das tentativas, prioriza cobertura dos 4 quadrantes e baixa sobreposicao.
            quad_count = len({_volante_quadrant(n) for n in cand})
            if attempt < 6000 and quad_count < 4:
                if fallback_candidate is None and all(len(cand_set & prev) <= max_overlap for prev in selected_sets):
                    fallback_candidate = cand
                continue

            overlap_limit = max_overlap if attempt < 11000 else max_overlap + 1
            if all(len(cand_set & prev) <= overlap_limit for prev in selected_sets):
                chosen = cand
                break

            if fallback_candidate is None:
                fallback_candidate = cand

        if chosen is None:
            chosen = fallback_candidate

        if chosen is None:
            raise RuntimeError(
                f"Nao foi possivel gerar o jogo #{idx + 1} satisfazendo todos os filtros combinatorios."
            )

        selected_sets.append(set(chosen))
        soma = sum(chosen)
        pares = sum(1 for n in chosen if n % 2 == 0)
        impares = NUMBERS_PER_GAME - pares
        linhas = dict(sorted(Counter(_volante_row(n) for n in chosen).items()))
        colunas = dict(sorted(Counter(_volante_col(n) for n in chosen).items()))
        quadrantes = dict(sorted(Counter(_volante_quadrant(n) for n in chosen).items()))
        finais = dict(sorted(Counter(n % 10 for n in chosen).items()))
        multiplos_10 = sum(1 for n in chosen if n % 10 == 0)
        mix = (
            sum(1 for n in chosen if n in stats.quentes),
            sum(1 for n in chosen if n in stats.frias),
            sum(1 for n in chosen if n in stats.intermediarias),
        )

        generated.append(
            GeneratedGame(
                indice=idx + 1,
                dezenas=chosen,
                soma=soma,
                pares=pares,
                impares=impares,
                linhas=linhas,
                colunas=colunas,
                quadrantes=quadrantes,
                finais=finais,
                multiplos_10=multiplos_10,
                mix=mix,
                justificativa=_build_justificativa(
                    chosen,
                    soma,
                    pares,
                    impares,
                    linhas,
                    colunas,
                    quadrantes,
                    finais,
                    multiplos_10,
                    mix,
                ),
            )
        )

    return generated


if __name__ == "__main__":
    from .fetcher import fetch_history

    hist = fetch_history()
    st = analyze_history(hist)
    jogos = generate_games(st, num_games=7, seed=42)
    print(f"Concursos: {st.total_concursos} | Viradas: {st.total_virada}")
    print("Top 10 Virada:", st.mais_frequentes_virada[:10])
    for j in jogos:
        print(f"Jogo {j.indice}: {j.dezenas} -> {j.justificativa}")
