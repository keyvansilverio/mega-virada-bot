"""Automacao web assistida com Playwright para preenchimento do volante nas Loterias Caixa.

TRAVA DE SEGURANCA:
- Nunca armazena, solicita ou preenche CPF, senha ou dados de pagamento.
- Executa obrigatoriamente com navegador visivel (headless=False).
- Pausa na tela do carrinho/login para autenticacao manual, resolucao de CAPTCHA e pagamento pelo usuario.
"""

from __future__ import annotations

import os
import re
from typing import Sequence

from playwright.sync_api import Locator, Page, TimeoutError as PlaywrightTimeoutError, sync_playwright
from rich.console import Console
from rich.panel import Panel

from .analyzer import GeneratedGame

DEFAULT_CAIXA_PORTAL_URL = "https://www.loteriasonline.caixa.gov.br/silce-web/"


class CaixaBettor:
    """Automacao assistida no portal Loterias Online da Caixa via Playwright."""

    def __init__(
        self,
        portal_url: str | None = None,
        slow_mo_ms: int | None = None,
        timeout_ms: int | None = None,
        console: Console | None = None,
    ) -> None:
        self.portal_url = portal_url or os.getenv("CAIXA_PORTAL_URL", DEFAULT_CAIXA_PORTAL_URL)
        self.slow_mo_ms = (
            slow_mo_ms
            if slow_mo_ms is not None
            else int(os.getenv("PLAYWRIGHT_SLOW_MO_MS", "250") or "250")
        )
        self.timeout_ms = (
            timeout_ms
            if timeout_ms is not None
            else int(os.getenv("PLAYWRIGHT_TIMEOUT_MS", "20000") or "20000")
        )
        self.console = console or Console()

    def _try_click(self, locator: Locator, timeout_ms: int = 3000) -> bool:
        """Tenta clicar em um elemento visivel sem falhar caso nao esteja presente."""
        try:
            target = locator.first
            target.wait_for(state="visible", timeout=timeout_ms)
            target.click(timeout=timeout_ms)
            return True
        except PlaywrightTimeoutError:
            return False
        except Exception:
            return False

    def _handle_initial_gates(self, page: Page) -> None:
        """Trata modais iniciais do portal (confirmacao de maioridade +18 e banner de cookies)."""
        age_selectors = [
            "button:has-text('Sim')",
            "#botaosim",
            "a:has-text('Sim')",
            "button:has-text('Tenho mais de 18')",
        ]
        for sel in age_selectors:
            if self._try_click(page.locator(sel), timeout_ms=2500):
                self.console.print("[dim]Confirmacao de idade (+18) aceita.[/dim]")
                page.wait_for_timeout(600)
                break

        cookie_selectors = [
            "button:has-text('Aceitar todos')",
            "button:has-text('Aceitar')",
            "#adopt-accept-all-button",
            "button:has-text('Prosseguir')",
        ]
        for sel in cookie_selectors:
            if self._try_click(page.locator(sel), timeout_ms=2000):
                page.wait_for_timeout(400)
                break

    def _select_modality(self, page: Page) -> str:
        """Seleciona Mega da Virada se disponivel no portal, ou faz fallback para Mega-Sena."""
        virada_candidates = [
            page.get_by_role("link", name=re.compile(r"Mega da Virada", re.IGNORECASE)),
            page.get_by_role("button", name=re.compile(r"Mega da Virada", re.IGNORECASE)),
            page.locator("a:has-text('Mega da Virada'), button:has-text('Mega da Virada')"),
            page.locator("[href*='mega-da-virada'], [href*='virada']"),
        ]
        for loc in virada_candidates:
            if self._try_click(loc, timeout_ms=3000):
                page.wait_for_timeout(1200)
                if self._volante_is_ready(page):
                    return "Mega da Virada"

        megasena_candidates = [
            page.get_by_role("link", name=re.compile(r"Mega-Sena", re.IGNORECASE)),
            page.get_by_role("button", name=re.compile(r"Mega-Sena", re.IGNORECASE)),
            page.locator("a:has-text('Mega-Sena'), button:has-text('Mega-Sena')"),
            page.locator("[href*='mega-sena']"),
        ]
        for loc in megasena_candidates:
            if self._try_click(loc, timeout_ms=3500):
                page.wait_for_timeout(1200)
                if self._volante_is_ready(page):
                    return "Mega-Sena"

        # Fallback direto pela rota hash do SPA da Caixa.
        base = self.portal_url.split("#")[0].rstrip("/")
        page.goto(f"{base}/#/mega-sena", wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        return "Mega-Sena"

    def _volante_is_ready(self, page: Page) -> bool:
        """Verifica se a grade do volante (01..60) ja esta renderizada na pagina."""
        for sel in ("#n01", "a#n01", "li:has-text('01')", "button:has-text('01')"):
            try:
                if page.locator(sel).first.is_visible(timeout=1500):
                    return True
            except Exception:
                continue
        return False

    def _click_number(self, page: Page, numero: int) -> None:
        """Clica na dezena formatada (01..60) no volante virtual."""
        formatted = f"{numero:02d}"
        candidates = [
            page.locator(f"#n{formatted}"),
            page.locator(f"a#n{formatted}"),
            page.locator(f"[data-numero='{formatted}'], [data-dezena='{formatted}']"),
            page.locator(".escolhe-numero a, .volante a, .numeros a, ul.chosen-numbers li a").filter(
                has_text=re.compile(rf"^\s*{formatted}\s*$")
            ),
            page.get_by_role("link", name=re.compile(rf"^\s*{formatted}\s*$")),
            page.get_by_role("button", name=re.compile(rf"^\s*{formatted}\s*$")),
        ]
        for loc in candidates:
            if self._try_click(loc, timeout_ms=2500):
                return
        raise RuntimeError(f"Nao foi possivel localizar a dezena {formatted} no volante virtual.")

    def _click_add_to_cart(self, page: Page) -> None:
        """Clica no botao 'Colocar no Carrinho' apos selecionar as 6 dezenas."""
        candidates = [
            page.locator("#colocarnocarrinho"),
            page.get_by_role("button", name=re.compile(r"Colocar no Carrinho", re.IGNORECASE)),
            page.get_by_role("link", name=re.compile(r"Colocar no Carrinho", re.IGNORECASE)),
            page.locator("button:has-text('Colocar no Carrinho'), a:has-text('Colocar no Carrinho')"),
        ]
        for loc in candidates:
            if self._try_click(loc, timeout_ms=4000):
                return
        raise RuntimeError("Nao foi possivel localizar o botao 'Colocar no Carrinho'.")

    def _open_cart_summary(self, page: Page) -> None:
        """Leva o usuario ate a area do carrinho/pagamento e encerra a automacao."""
        cart_candidates = [
            page.locator("#irparapagamento"),
            page.get_by_role("button", name=re.compile(r"Ir para pagamento|Carrinho", re.IGNORECASE)),
            page.get_by_role("link", name=re.compile(r"Ir para pagamento|Carrinho", re.IGNORECASE)),
            page.locator("a:has-text('Ir para pagamento'), button:has-text('Ir para pagamento')"),
        ]
        for loc in cart_candidates:
            if self._try_click(loc, timeout_ms=3000):
                break

    def fill_games(self, games: Sequence[GeneratedGame | Sequence[int]]) -> None:
        """Abre o navegador visivel, preenche os jogos no volante e pausa antes do login/pagamento."""
        if not games:
            raise ValueError("Nenhum jogo informado para preenchimento.")

        normalized_games: list[list[int]] = []
        for g in games:
            dezenas = list(g.dezenas) if isinstance(g, GeneratedGame) else [int(x) for x in g]
            normalized_games.append(sorted(dezenas))

        self.console.print(
            Panel.fit(
                "[bold yellow]TRAVA DE SEGURANCA ATIVA[/bold yellow]\n"
                "• Navegador visivel (headless=False) para acompanhamento em tempo real.\n"
                "• Nenhuma credencial (CPF/senha) sera lida ou preenchida pelo bot.\n"
                "• O bot ira parar no carrinho para voce fazer login manual, CAPTCHA e pagamento.",
                border_style="yellow",
                title="Loterias Online Caixa",
            )
        )

        with sync_playwright() as p:
            # Obrigatoriamente headless=False conforme regra de seguranca e acompanhamento visual.
            browser = p.chromium.launch(headless=False, slow_mo=self.slow_mo_ms)
            context = browser.new_context(viewport={"width": 1366, "height": 900}, locale="pt-BR")
            page = context.new_page()
            page.set_default_timeout(self.timeout_ms)

            try:
                self.console.print(f"[cyan]Acessando portal oficial:[/cyan] {self.portal_url}")
                page.goto(self.portal_url, wait_until="domcontentloaded")
                page.wait_for_timeout(1500)

                self._handle_initial_gates(page)
                modalidade = self._select_modality(page)
                self.console.print(f"[green]Modalidade selecionada:[/green] {modalidade}")

                for idx, dezenas in enumerate(normalized_games, start=1):
                    formatted_list = [f"{n:02d}" for n in dezenas]
                    self.console.print(
                        f"[bold cyan]Preenchendo Jogo {idx}/{len(normalized_games)}:[/bold cyan] "
                        + " - ".join(formatted_list)
                    )
                    for numero in dezenas:
                        self._click_number(page, numero)
                        page.wait_for_timeout(120)

                    self._click_add_to_cart(page)
                    page.wait_for_timeout(900)

                self._open_cart_summary(page)

                self.console.print(
                    Panel.fit(
                        "[bold green]Todos os jogos foram adicionados ao carrinho![/bold green]\n\n"
                        "Proximos passos MANUAIS no navegador aberto:\n"
                        "1. Confira todas as dezenas no carrinho de apostas.\n"
                        "2. Clique para finalizar e realize seu login (CPF/senha) manualmente.\n"
                        "3. Resolva eventuais CAPTCHAs e conclua o pagamento diretamente no site da Caixa.\n\n"
                        "[bold]Pressione ENTER aqui no terminal somente quando terminar ou desejar fechar o navegador.[/bold]",
                        border_style="green",
                        title="Pausa Obrigatoria — Acao Manual Necessaria",
                    )
                )
                input()
            finally:
                context.close()
                browser.close()
