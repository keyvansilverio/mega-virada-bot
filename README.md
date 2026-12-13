# mega-virada-bot

Projeto em Python para **análise estatística do histórico oficial da Mega-Sena (com foco na Mega da Virada)** e **automação assistida no portal Loterias Online da Caixa** usando Playwright.

> **Aviso Matemático:** Cada sorteio da Mega-Sena é um evento independente (probabilidade idêntica de **1 em 50.063.860** para qualquer combinação de 6 dezenas). As heurísticas estatísticas deste projeto servem exclusivamente para evitar combinações atípicas na prática e reduzir a chance de divisão de prêmio em caso de acerto.

---

## Estrutura do Projeto

```text
mega-virada-bot/
├── data/
│   └── historico_megasena.json   # Cache local gerado automaticamente
├── src/
│   ├── __init__.py
│   ├── fetcher.py                # Coleta e sincronização incremental via API da Caixa / espelhos
│   ├── analyzer.py               # Motor estatístico e filtros combinatórios
│   └── bettor.py                 # Automação assistida via Playwright (headless=False)
├── .env.example
├── .gitignore
├── main.py                       # CLI interativa (Rich)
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

1. **Executar análise + CLI interativa (pergunta ao final se deseja abrir o navegador):**
   ```bash
   python main.py
   ```

2. **Apenas coletar, analisar e gerar os 7 jogos (sem abrir navegador):**
   ```bash
   python main.py --no-bet
   ```

3. **Forçar atualização completa da base e usar semente fixa:**
   ```bash
   python main.py --refresh --seed 2026 --no-bet
   ```

---

## Regras do Motor Estatístico (`src/analyzer.py`)

Todos os 7 jogos gerados passam obrigatoriamente pelas seguintes validações:
- **Equilíbrio Par/Ímpar:** apenas `3P/3I`, `4P/2I` ou `2P/4I`.
- **Soma das Dezenas:** entre `150` e `220` (faixa de maior concentração histórica).
- **Distribuição Espacial (Volante 6×10):** máximo de 2 dezenas na mesma linha e máximo de 2 na mesma coluna, distribuídas em pelo menos 3 quadrantes (priorizando os 4 quadrantes).
- **Sequências:** proibidas sequências de 3 ou mais números consecutivos.
- **Múltiplos de 10 e Finais:** máximo de 1 múltiplo de 10 por jogo e no mínimo 5 dígitos finais distintos (evitando concentração em um mesmo final).
- **Mix Estatístico & Anti-Repetição:** partição disjunta entre dezenas *quentes*, *frias* (mais atrasadas) e *intermediárias*, garantindo presença das três faixas em cada jogo e bloqueando combinações já sorteadas na história da Mega-Sena.

---

## Trava de Segurança (`src/bettor.py`)

- O navegador abre sempre em modo visível (`headless=False`).
- O bot **nunca** armazena, lê ou preenche CPF, senha ou dados de pagamento.
- Após preencher os jogos no volante e adicioná-los ao carrinho, a execução **pausa obrigatoriamente** para que você faça o login manual, resolva eventuais CAPTCHAs, confira os números e autorize o pagamento diretamente no site oficial da Caixa.
