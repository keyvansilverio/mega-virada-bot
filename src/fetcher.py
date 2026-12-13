"""Coleta e cache local do historico oficial de sorteios da Mega-Sena e Mega da Virada."""

from __future__ import annotations

import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

CAIXA_API_BASE = "https://servicebus2.caixa.gov.br/portaldeloterias/api/megasena"
BULK_API_URL = "https://loteriascaixa-api.herokuapp.com/api/megasena"
FALLBACK_API_BASE = "https://api.guidi.dev.br/loteria/megasena"
DEFAULT_CACHE_PATH = Path(__file__).resolve().parent.parent / "data" / "historico_megasena.json"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


def _build_session() -> requests.Session:
    """Cria sessao HTTP com retries para lidar com instabilidades transitorias."""
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    retry = Retry(
        total=3,
        backoff_factor=0.6,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=16, pool_maxsize=16)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def is_mega_da_virada(data_str: str, concurso_especial: bool) -> bool:
    """Identifica se o concurso corresponde a uma edicao da Mega da Virada.

    A Mega da Virada foi inaugurada em 31/12/2009 (concurso 1140).
    Nas edicoes de 2009 a 2016, a API da Caixa retorna indicadorConcursoEspecial == 1,
    e em casos excepcionais (como 2025/2026, concurso 2955) o sorteio ocorreu em 01/01/2026.
    Concursos especiais fora da virada de ano (ex: 3010 em 24/05/2026) sao excluidos.
    """
    if not data_str:
        return False
    try:
        dt = datetime.strptime(data_str.strip(), "%d/%m/%Y")
    except ValueError:
        return False

    if dt.year >= 2009 and dt.month == 12 and dt.day == 31:
        return True

    if concurso_especial and dt.year >= 2009:
        if (dt.month == 12 and dt.day >= 28) or (dt.month == 1 and dt.day <= 5):
            return True

    return False


def _parse_dezenas(raw_dezenas: Any) -> list[int] | None:
    """Valida e normaliza as 6 dezenas sorteadas para lista ordenada de inteiros (1..60)."""
    if not isinstance(raw_dezenas, list) or len(raw_dezenas) != 6:
        return None
    try:
        nums = sorted({int(x) for x in raw_dezenas})
    except (TypeError, ValueError):
        return None
    if len(nums) != 6 or any(n < 1 or n > 60 for n in nums):
        return None
    return nums


def _normalize_caixa_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Normaliza resposta da API oficial da Caixa (ou Guidi espelho) para o schema canonico."""
    concurso_raw = payload.get("numero")
    data_str = str(payload.get("dataApuracao") or "").strip()
    dezenas = _parse_dezenas(payload.get("listaDezenas"))
    if concurso_raw is None or not data_str or dezenas is None:
        return None

    try:
        concurso = int(concurso_raw)
    except (TypeError, ValueError):
        return None

    indicador_especial = payload.get("indicadorConcursoEspecial")
    concurso_especial = bool(indicador_especial == 2)
    valor_estimado = payload.get("valorEstimadoProximoConcurso")
    try:
        valor_float = float(valor_estimado) if valor_estimado is not None else None
    except (TypeError, ValueError):
        valor_float = None

    return {
        "concurso": concurso,
        "data": data_str,
        "dezenas": dezenas,
        "concurso_especial": concurso_especial,
        "mega_da_virada": is_mega_da_virada(data_str, concurso_especial),
        "acumulado": bool(payload.get("acumulado", False)),
        "valor_estimado_proximo": valor_float,
    }


def _normalize_bulk_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Normaliza registro retornado pelo endpoint bulk loteriascaixa-api."""
    concurso_raw = payload.get("concurso")
    data_str = str(payload.get("data") or "").strip()
    dezenas = _parse_dezenas(payload.get("dezenas"))
    if concurso_raw is None or not data_str or dezenas is None:
        return None

    try:
        concurso = int(concurso_raw)
    except (TypeError, ValueError):
        return None

    concurso_especial = bool(payload.get("concursoEspecial", False))
    valor_estimado = payload.get("valorEstimadoProximoConcurso")
    try:
        valor_float = float(valor_estimado) if valor_estimado is not None else None
    except (TypeError, ValueError):
        valor_float = None

    return {
        "concurso": concurso,
        "data": data_str,
        "dezenas": dezenas,
        "concurso_especial": concurso_especial,
        "mega_da_virada": is_mega_da_virada(data_str, concurso_especial),
        "acumulado": bool(payload.get("acumulou", False)),
        "valor_estimado_proximo": valor_float,
    }


def fetch_latest_caixa_draw(session: requests.Session | None = None) -> dict[str, Any] | None:
    """Busca o concurso mais recente diretamente na API oficial da Caixa (com fallback)."""
    own_session = session is None
    sess = session or _build_session()
    try:
        for url in (CAIXA_API_BASE, f"{FALLBACK_API_BASE}/ultimo"):
            try:
                resp = sess.get(url, timeout=12)
                if resp.status_code == 200:
                    normalized = _normalize_caixa_payload(resp.json())
                    if normalized:
                        return normalized
            except Exception:
                continue
        return None
    finally:
        if own_session:
            sess.close()


def fetch_single_caixa_draw(session: requests.Session, concurso: int) -> dict[str, Any] | None:
    """Busca um concurso especifico na API da Caixa, com fallback para Guidi."""
    for url in (f"{CAIXA_API_BASE}/{concurso}", f"{FALLBACK_API_BASE}/{concurso}"):
        try:
            resp = session.get(url, timeout=12)
            if resp.status_code == 200:
                normalized = _normalize_caixa_payload(resp.json())
                if normalized:
                    return normalized
        except Exception:
            continue
    return None


def fetch_bulk_history(session: requests.Session | None = None) -> list[dict[str, Any]]:
    """Coleta todo o historico disponivel via API comunitaria consolidada."""
    own_session = session is None
    sess = session or _build_session()
    try:
        resp = sess.get(BULK_API_URL, timeout=30)
        resp.raise_for_status()
        raw_list = resp.json()
        if not isinstance(raw_list, list):
            return []
        draws: list[dict[str, Any]] = []
        for item in raw_list:
            if isinstance(item, dict):
                norm = _normalize_bulk_payload(item)
                if norm:
                    draws.append(norm)
        draws.sort(key=lambda d: d["concurso"])
        return draws
    finally:
        if own_session:
            sess.close()


def _fetch_range_caixa(
    session: requests.Session,
    start_concurso: int,
    end_concurso: int,
    max_workers: int = 8,
) -> list[dict[str, Any]]:
    """Busca um intervalo de concursos na API da Caixa em paralelo controlado."""
    if end_concurso < start_concurso:
        return []
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(fetch_single_caixa_draw, session, num): num
            for num in range(start_concurso, end_concurso + 1)
        }
        for fut in as_completed(futures):
            draw = fut.result()
            if draw is not None:
                results.append(draw)
    results.sort(key=lambda d: d["concurso"])
    return results


def _merge_and_deduplicate(draws: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicatas por numero do concurso e ordena de forma crescente."""
    by_num: dict[int, dict[str, Any]] = {}
    for item in draws:
        num = int(item["concurso"])
        # Garante recalculo consistente do flag mega_da_virada mesmo ao carregar cache antigo.
        item["mega_da_virada"] = is_mega_da_virada(
            str(item.get("data", "")),
            bool(item.get("concurso_especial", False)),
        )
        by_num[num] = item
    return [by_num[k] for k in sorted(by_num)]


def load_cached_history(cache_path: Path = DEFAULT_CACHE_PATH) -> list[dict[str, Any]]:
    """Carrega o historico armazenado no cache local JSON, se existir."""
    path = Path(cache_path)
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        raw_draws = data.get("concursos", []) if isinstance(data, dict) else data
        if not isinstance(raw_draws, list):
            return []
        valid: list[dict[str, Any]] = []
        for item in raw_draws:
            if isinstance(item, dict) and _parse_dezenas(item.get("dezenas")) is not None:
                valid.append(item)
        return _merge_and_deduplicate(valid)
    except Exception:
        return []


def save_cached_history(
    draws: list[dict[str, Any]],
    source: str,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> Path:
    """Salva o historico consolidado em disco de forma atomica."""
    path = Path(cache_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "total_concursos": len(draws),
        "concursos": draws,
    }
    fd, tmp_name = tempfile.mkstemp(prefix=".megasena_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
            json.dump(payload, tmp_fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return path


def fetch_history(
    force_refresh: bool = False,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> list[dict[str, Any]]:
    """Obtem o historico completo da Mega-Sena com cache local e sincronizacao incremental.

    Fluxo:
    1. Carrega cache local (se nao estiver em force_refresh).
    2. Consulta o concurso mais recente na API oficial da Caixa.
    3. Se necessario, baixa historico completo via bulk API e complementa concursos novos pela Caixa.
    4. Salva o resultado consolidado em `cache_path`.
    """
    path = Path(cache_path)
    cached = [] if force_refresh else load_cached_history(path)

    with _build_session() as session:
        latest_caixa = fetch_latest_caixa_draw(session)
        latest_num = latest_caixa["concurso"] if latest_caixa else None

        # Cache ja esta sincronizado com o ultimo concurso oficial.
        if cached and not force_refresh:
            max_cached = cached[-1]["concurso"]
            if latest_num is None or max_cached >= latest_num:
                return cached

            missing = _fetch_range_caixa(session, max_cached + 1, latest_num)
            if latest_caixa is not None:
                missing.append(latest_caixa)
            merged = _merge_and_deduplicate(cached + missing)
            save_cached_history(merged, source="cache+caixa_incremental", cache_path=path)
            return merged

        # Carga inicial ou atualizacao completa.
        bulk_draws: list[dict[str, Any]] = []
        source_label = "loteriascaixa_bulk+caixa"
        try:
            bulk_draws = fetch_bulk_history(session)
        except Exception:
            bulk_draws = []

        if bulk_draws:
            max_bulk = bulk_draws[-1]["concurso"]
            extras: list[dict[str, Any]] = []
            if latest_num is not None and max_bulk < latest_num:
                extras = _fetch_range_caixa(session, max_bulk + 1, latest_num)
            if latest_caixa is not None:
                extras.append(latest_caixa)
            merged = _merge_and_deduplicate(bulk_draws + extras)
            save_cached_history(merged, source=source_label, cache_path=path)
            return merged

        # Fallback: se a bulk API falhar, usa cache existente + incremental ou busca direta Caixa.
        existing = load_cached_history(path)
        if existing:
            if latest_num is not None and existing[-1]["concurso"] < latest_num:
                extras = _fetch_range_caixa(session, existing[-1]["concurso"] + 1, latest_num)
                if latest_caixa is not None:
                    extras.append(latest_caixa)
                existing = _merge_and_deduplicate(existing + extras)
                save_cached_history(existing, source="cache_fallback+caixa", cache_path=path)
            return existing

        if latest_num is not None:
            direct_draws = _fetch_range_caixa(session, 1, latest_num, max_workers=12)
            if latest_caixa is not None:
                direct_draws.append(latest_caixa)
            merged = _merge_and_deduplicate(direct_draws)
            if merged:
                save_cached_history(merged, source="caixa_direct", cache_path=path)
                return merged

    raise RuntimeError("Nao foi possivel coletar o historico da Mega-Sena a partir das APIs nem do cache local.")


def get_virada_draws(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Filtra e retorna os concursos da Mega da Virada em ordem crescente."""
    return [draw for draw in history if draw.get("mega_da_virada")]


if __name__ == "__main__":
    draws = fetch_history()
    virada = get_virada_draws(draws)
    print(f"Total de concursos carregados: {len(draws)}")
    if draws:
        print(f"Periodo: {draws[0]['concurso']} ({draws[0]['data']}) -> {draws[-1]['concurso']} ({draws[-1]['data']})")
    print(f"Edicoes da Mega da Virada identificadas: {len(virada)}")
    for v in virada[-5:]:
        print(f"  Concurso {v['concurso']} ({v['data']}): {v['dezenas']}")
