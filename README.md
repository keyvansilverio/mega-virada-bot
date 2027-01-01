# mega-virada-bot

Projeto em Python para **análise estatística do histórico oficial da Mega-Sena (com foco na Mega da Virada)**, **conferência automática de apostas** e **automação assistida no portal Loterias Online da Caixa** usando Playwright.

> **Aviso Matemático:** Cada sorteio da Mega-Sena é um evento independente (probabilidade idêntica de **1 em 50.063.860** para qualquer combinação de 6 dezenas). As heurísticas estatísticas deste projeto servem exclusivamente para evitar combinações atípicas na prática, maximizar cobertura entre volantes e reduzir a chance de divisão de prêmio em caso de acerto.

---

## Estrutura do Projeto

```text
mega-virada-bot/
├── data/
│   ├── historico_megasena.json       # Cache local gerado automaticamente
│   └── jogos_gerados_*.json          # Volantes salvos automaticamente (ignorado no Git)
├── src/
│   ├── __init__.py
│   ├── fetcher.py                    # Coleta e sincronização incremental via API da Caixa / espelhos
│   ├── analyzer.py                   # Motor estatístico, backtest empírico e otimizador de cobertura
│   ├── storage.py                    # Persistência local e conferência de resultados
│   └── bettor.py                     # Automação assistida via Playwright (headless=False)
├── .env.example
├── .gitignore
├── main.py                           # CLI interativa (Rich)
├── README.md
└── requirements.txt
```

---

## Instalação

Recomenda-se Python 3.12+:

```bash
cd mega-virada-bot
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env
```

---

## Como Executar

1. **Executar análise, gerar e salvar 7 jogos + perguntar sobre o navegador:**
   ```bash
   python main.py
   ```

2. **Apenas gerar e salvar os 7 jogos no perfil padrão (`estrito`) ou calibrado (`calibrado`):**
   ```bash
   python main.py --no-bet
   python main.py --perfil calibrado --no-bet
   ```

3. **Conferir o último arquivo salvo em `data/jogos_gerados_*.json` contra um resultado:**
   ```bash
   python main.py --conferir "49 35 54 59 15 05"
   ```
   Ou especificando um arquivo de jogos:
   ```bash
   python main.py --conferir "49 35 54 59 15 05" --jogos-file data/jogos_gerados_20261220_190000.json
   ```

4. **Forçar atualização completa da base e usar semente fixa:**
   ```bash
   python main.py --refresh --seed 2026 --no-bet
   ```

---

## Perfis do Motor Estatístico (`src/analyzer.py`)

O gerador utiliza um **otimizador de cobertura do portfólio** (priorizando sobreposição máxima de apenas 1 dezena entre jogos, cobrindo tipicamente de **38 a 42 dezenas distintas** do volante nos 7 jogos) e bloqueio anti-calendário (máx. 4 dezenas ≤ 31):

- **`estrito` (padrão):** Par/Ímpar `3P/3I`, `4P/2I` ou `2P/4I`; soma `150–220`; máx. 2 dezenas por linha e por coluna; ≥ 3 quadrantes; sem triplas consecutivas; ≥ 5 finais distintos (máx. 1 múltiplo de 10); mix Q/F/I; nunca sorteado antes.
- **`calibrado` (ajustado via backtest empírico):** amplia soma para `140–230` (74,3% dos sorteios), aceita ≥ 4 finais distintos com máx. 2 por dígito (95,4% dos sorteios) e permite até 1 jogo com paridade `1P/5I` ou `5P/1I` (como nas últimas Mega da Virada), elevando a aderência histórica na Mega da Virada sem perder proteção contra combinações atípicas.

---

## Trava de Segurança (`src/bettor.py`)

- O navegador abre sempre em modo visível (`headless=False`).
- O bot **nunca** armazena, lê ou preenche CPF, senha ou dados de pagamento.
- Após preencher os jogos no volante e adicioná-los ao carrinho, a execução **pausa obrigatoriamente** para que você faça o login manual, resolva eventuais CAPTCHAs, confira os números e autorize o pagamento diretamente no site oficial da Caixa.
