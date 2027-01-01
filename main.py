"""CLI interativa do mega-virada-bot para analise estatistica, conferencia e aposta assistida."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm
from rich.table import Table

from src.analyzer import (
    VALID_PROFILES,
    HistoricalStats,
    analyze_history,
    compute_backtest_insights,
    generate_games,
)
from src.bettor import CaixaBettor
from src.fetcher import DEFAULT_CACHE_PATH, fetch_history
from src.storage import (
    check_games_against_result,
    load_generated_games,
    parse_drawn_numbers,
    save_generated_games,
)


def _format_dezenas(dezenas: list[int], highlight: set[int] | None = None) -> str:
    if not highlight:
        return "  ".join(f"{n:02d}" for n in dezenas)
    parts: list[str] = []
    for n in dezenas:
        if n in highlight:
            parts.append(f"[bold green]{n:02d}[/bold green]")
        else:
            parts.append(f"[dim]{n:02d}[/dim]")
    return "  ".join(parts)


def _render_overview(console: Console, stats: HistoricalStats, backtest: dict) -> None:
    """Exibe resumo da base historica, backtest empirico e os ultimos sorteios."""
    ultimo = stats.ultimo_concurso
    ultima_virada = stats.sorteios_virada[0] if stats.sorteios_virada else None

    virada_txt = (
        f"Concurso {ultima_virada['concurso']} ({ultima_virada['data']}): "
        f"[bold magenta]{_format_dezenas(ultima_virada['dezenas'])}[/bold magenta]"
        if ultima_virada
        else "Nenhuma edicao identificada"
    )

    g_bt = backtest["geral"]
    v_bt = backtest["virada"]

    console.print(
        Panel.fit(
            f"[bold cyan]mega-virada-bot[/bold cyan] — Analise Estatistica & Automacao Assistida\n"
            f"[dim]Aviso matematico: cada sorteio e independente (1 em 50.063.860 por volante de 6 dezenas).\n"
            f"As heuristicas abaixo evitam padroes atipicos e reduzem o risco de divisao de premio.[/dim]\n\n"
            f"• [bold]Concursos analisados:[/bold] {stats.total_concursos} "
            f"(ultimo: #{ultimo['concurso']} em {ultimo['data']})\n"
            f"• [bold]Edicoes da Mega da Virada na base:[/bold] {stats.total_virada}\n"
            f"• [bold]Ultima Mega da Virada:[/bold] {virada_txt}\n"
            f"• [bold]Soma historica das dezenas:[/bold] media {stats.soma_media_historica:.1f} | "
            f"mediana {stats.soma_mediana_historica:.1f} | "
            f"{stats.percentual_soma_150_220:.1f}% na faixa 150-220\n"
            f"• [bold]Backtest empirico (aderencia):[/bold] perfil [cyan]estrito[/cyan] cobre "
            f"{g_bt['estrito_pct']}% geral / {v_bt['estrito_pct']}% Virada | "
            f"perfil [magenta]calibrado[/magenta] cobre {g_bt['calibrado_pct']}% geral / {v_bt['calibrado_pct']}% Virada",
            border_style="cyan",
            title="Resumo da Base Historica",
        )
    )

    recent_table = Table(title="Ultimos 5 Sorteios da Mega-Sena", box=box.ROUNDED, header_style="bold cyan")
    recent_table.add_column("Concurso", justify="right", style="bold")
    recent_table.add_column("Data", justify="center")
    recent_table.add_column("Dezenas Sorteadas", justify="center", style="green")
    recent_table.add_column("Soma", justify="right")
    recent_table.add_column("Tipo", justify="center")

    for draw in stats.ultimos_sorteios:
        tipo = "[magenta]Mega da Virada[/magenta]" if draw.get("mega_da_virada") else "Regular"
        recent_table.add_row(
            str(draw["concurso"]),
            str(draw["data"]),
            _format_dezenas(draw["dezenas"]),
            str(sum(draw["dezenas"])),
            tipo,
        )
    console.print(recent_table)


def _render_frequencies(console: Console, stats: HistoricalStats) -> None:
    """Exibe ranking da Mega da Virada, dezenas quentes gerais e mais atrasadas."""
    df = stats.tabela_dezenas.set_index("dezena")

    virada_table = Table(
        title=f"Top 15 Dezenas Mais Frequentes na Mega da Virada ({stats.total_virada} edicoes)",
        box=box.ROUNDED,
        header_style="bold magenta",
    )
    virada_table.add_column("#", justify="right", style="dim")
    virada_table.add_column("Dezena", justify="center", style="bold magenta")
    virada_table.add_column("Aparicoes Virada", justify="right")
    virada_table.add_column("Freq. Geral", justify="right")
    virada_table.add_column("Atraso Atual (concursos)", justify="right")
    virada_table.add_column("Faixa", justify="center")

    for rank, (dezena, freq_v) in enumerate(stats.mais_frequentes_virada[:15], start=1):
        row = df.loc[dezena]
        virada_table.add_row(
            str(rank),
            f"{dezena:02d}",
            str(freq_v),
            f"{int(row['frequencia_geral'])} ({row['percentual_geral']:.1f}%)",
            str(int(row["atraso"])),
            str(row["categoria"]),
        )
    console.print(virada_table)

    quentes_str = ", ".join(f"{d:02d} ({c}x)" for d, c in stats.mais_frequentes_geral[:10])
    atrasadas_str = ", ".join(f"{d:02d} ({a} atr.)" for d, a in stats.mais_atrasadas[:10])
    console.print(
        Panel(
            f"[bold green]Top 10 Quentes (Historico Geral):[/bold green] {quentes_str}\n"
            f"[bold blue]Top 10 Mais Atrasadas (Frias):[/bold blue] {atrasadas_str}",
            border_style="blue",
            title="Destaques Gerais (1 a 60)",
        )
    )


def _render_games(
    console: Console,
    games: list,
    profile: str,
    saved_path: Path | None,
) -> None:
    """Exibe os jogos gerados e a justificativa detalhada de cada combinacao."""
    games_table = Table(
        title=f"{len(games)} Jogos Gerados — Perfil '{profile}' (Otimizador de Cobertura)",
        box=box.ROUNDED,
        header_style="bold green",
    )
    games_table.add_column("Jogo", justify="center", style="bold")
    games_table.add_column("Dezenas", justify="center", style="bold yellow")
    games_table.add_column("Soma", justify="right")
    games_table.add_column("Par/Impar", justify="center")
    games_table.add_column("Lin/Col/Quad", justify="center")
    games_table.add_column("Finais / M10", justify="center")
    games_table.add_column("Mix (Q/F/I)", justify="center")

    all_nums: set[int] = set()
    for g in games:
        all_nums.update(g.dezenas)
        q, f, m = g.mix
        games_table.add_row(
            f"#{g.indice}",
            _format_dezenas(g.dezenas),
            str(g.soma),
            f"{g.pares}P / {g.impares}I",
            f"{len(g.linhas)}L / {len(g.colunas)}C / {len(g.quadrantes)}Q",
            f"{len(g.finais)} dist. / {g.multiplos_10}",
            f"{q}Q / {f}F / {m}I",
        )
    console.print(games_table)

    max_overlap = 0
    for i in range(len(games)):
        for j in range(i + 1, len(games)):
            overlap = len(set(games[i].dezenas) & set(games[j].dezenas))
            if overlap > max_overlap:
                max_overlap = overlap

    just_lines = [
        f"[bold yellow]Jogo #{g.indice}[/bold yellow] ([bold]{_format_dezenas(g.dezenas)}[/bold]): {g.justificativa}"
        for g in games
    ]
    just_lines.append(
        f"\n[dim]Cobertura do conjunto: {len(all_nums)}/60 dezenas distintas utilizadas ({100*len(all_nums)/60:.1f}%) | "
        f"Sobreposicao maxima entre quaisquer 2 jogos: {max_overlap} dezenas.[/dim]"
    )
    if saved_path is not None:
        just_lines.append(f"[cyan]Jogos salvos automaticamente em:[/cyan] {saved_path}")

    console.print(
        Panel(
            "\n".join(just_lines),
            border_style="green",
            title="Justificativa Estatistica por Jogo",
        )
    )


def _render_check_report(
    console: Console,
    source_path: Path,
    payload: dict,
    report: dict,
) -> None:
    """Exibe tabela de conferencia dos jogos salvos contra um resultado oficial."""
    sorteio = report["sorteio"]
    sorteio_set = set(sorteio)

    console.print(
        Panel.fit(
            f"[bold cyan]Conferencia de Jogos[/bold cyan]\n"
            f"• [bold]Arquivo conferido:[/bold] {source_path}\n"
            f"• [bold]Perfil / Seed:[/bold] {payload.get('perfil', 'N/A')} | seed={payload.get('seed', 'aleatorio')}\n"
            f"• [bold]Resultado informado:[/bold] [bold magenta]{_format_dezenas(sorteio)}[/bold magenta] "
            f"(Soma: {report['soma_sorteio']})\n"
            f"• [bold]Dezenas do sorteio cobertas no conjunto:[/bold] "
            f"{len(report['dezenas_sorteio_cobertas'])}/6 "
            f"({_format_dezenas(report['dezenas_sorteio_cobertas']) if report['dezenas_sorteio_cobertas'] else 'nenhuma'})",
            border_style="magenta",
            title="Resultado da Conferencia",
        )
    )

    table = Table(title="Acertos por Volante", box=box.ROUNDED, header_style="bold magenta")
    table.add_column("Jogo", justify="center", style="bold")
    table.add_column("Dezenas Apostadas", justify="center")
    table.add_column("Acertos", justify="center")
    table.add_column("Dezenas Acertadas", justify="center", style="green")
    table.add_column("Resultado", justify="center")

    for r in report["resultados"]:
        qtd = r["qtd_acertos"]
        faixa_style = "[bold green]" if qtd >= 4 else ("[yellow]" if qtd == 3 else "[dim]")
        end_style = "[/bold green]" if qtd >= 4 else ("[/yellow]" if qtd == 3 else "[/dim]")
        acertos_str = _format_dezenas(r["acertos"]) if r["acertos"] else "—"
        table.add_row(
            f"#{r['indice']}",
            _format_dezenas(r["dezenas"], highlight=sorteio_set),
            str(qtd),
            acertos_str,
            f"{faixa_style}{r['faixa']}{end_style}",
        )
    console.print(table)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="mega-virada-bot: Analise estatistica da Mega-Sena, conferencia e aposta assistida."
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Forca a atualizacao completa do cache local a partir das APIs.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Semente aleatoria para reproducibilidade da geracao de jogos.",
    )
    parser.add_argument(
        "--games",
        type=int,
        default=7,
        help="Quantidade de jogos de 6 dezenas a gerar (padrao: 7).",
    )
    parser.add_argument(
        "--perfil",
        choices=VALID_PROFILES,
        default="estrito",
        help="Perfil dos filtros: 'estrito' (padrao original) ou 'calibrado' (ajustado via backtest).",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Nao salva o arquivo JSON em data/jogos_gerados_*.json.",
    )
    parser.add_argument(
        "--conferir",
        type=str,
        default=None,
        help="Confere jogos salvos contra as 6 dezenas sorteadas (ex: '49 35 54 59 15 05').",
    )
    parser.add_argument(
        "--jogos-file",
        type=Path,
        default=None,
        help="Caminho de um arquivo JSON especifico de jogos para usar com --conferir.",
    )
    parser.add_argument(
        "--no-bet",
        action="store_true",
        help="Exibe apenas a analise e os jogos gerados, sem perguntar sobre automacao no navegador.",
    )
    return parser.parse_args()


def main() -> int:
    load_dotenv()
    args = parse_args()
    console = Console()

    if args.conferir:
        drawn = parse_drawn_numbers(args.conferir)
        source_path, payload = load_generated_games(args.jogos_file)
        report = check_games_against_result(payload, drawn)
        _render_check_report(console, source_path, payload, report)
        return 0

    seed = args.seed
    if seed is None:
        env_seed = os.getenv("RANDOM_SEED", "").strip()
        if env_seed:
            seed = int(env_seed)

    cache_env = os.getenv("CACHE_PATH", "").strip()
    cache_path = Path(cache_env) if cache_env else DEFAULT_CACHE_PATH

    with console.status("[bold cyan]Coletando e sincronizando historico da Mega-Sena...[/bold cyan]"):
        history = fetch_history(force_refresh=args.refresh, cache_path=cache_path)
        stats = analyze_history(history)
        backtest = compute_backtest_insights(history)
        games = generate_games(stats, num_games=args.games, seed=seed, profile=args.perfil)

    saved_path: Path | None = None
    if not args.no_save:
        saved_path = save_generated_games(
            games,
            stats,
            seed=seed,
            profile=args.perfil,
            data_dir=cache_path.parent,
        )

    _render_overview(console, stats, backtest)
    _render_frequencies(console, stats)
    _render_games(console, games, profile=args.perfil, saved_path=saved_path)

    if args.no_bet:
        return 0

    if Confirm.ask(
        "\nDeseja abrir o navegador visivel (Playwright) para preencher esses jogos no portal Loterias Caixa?",
        default=False,
    ):
        bettor = CaixaBettor(console=console)
        bettor.fill_games(games)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
