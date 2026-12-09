<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
  <img src="docs/images/logo.svg" alt="Data Pulse" width="300">
</picture>

**Painel local de SEO para acompanhar uma carteira inteira de sites com dados do Google Analytics 4 e do Search Console.**

[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-121212)](LICENSE)
![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-3-06B6D4?logo=tailwindcss&logoColor=white)
![ECharts](https://img.shields.io/badge/ECharts-AA344D?logo=apacheecharts&logoColor=white)
![Plataforma](https://img.shields.io/badge/plataforma-Windows-0078D4)

[Recursos](#recursos) · [Como funciona](#como-funciona) · [Instalação](#instalação) · [Uso](#uso) · [Segurança](#segurança) · [Licença](#licença)

<img src="docs/images/demo.gif" alt="Demonstração: visão geral da carteira, troca de período, busca rápida e tela do cliente" width="860">

<sub>Todas as imagens usam uma base de demonstração com clientes, domínios e números fictícios.</sub>

</div>

---

## Sobre

O Data Pulse coleta todo dia os dados de GA4 e Search Console de cada cliente, guarda o histórico num banco local e mostra num só lugar o que subiu, o que caiu e onde o tracking quebrou. Ele foi pensado para quem cuida de dezenas de sites ao mesmo tempo e precisa saber, em poucos segundos, onde olhar primeiro.

Tudo roda na sua máquina. Não há servidor externo, conta própria nem envio de dados para terceiros: a única comunicação é com as APIs do Google, usando o seu próprio login.

## Recursos

- **Visão geral da carteira:** cliques e sessões orgânicas somados, transações, receita e leads, tendência de 90 dias, maiores quedas e altas da semana e um card por cliente com variação e mini-gráfico.
- **Tela do cliente:** GSC e GA4 lado a lado, comparação com o período anterior e com o ano passado, gráficos diários, semanais ou mensais com anotações, sessões por canal e as páginas e consultas que mais ganharam e perderam entre dois períodos.
- **Alertas automáticos:** quedas de desempenho (semana atual contra a anterior e contra a média das 4 anteriores) e problemas de tracking, como transações zeradas com sessões normais, conversões caindo mais que as sessões, dias sem dados e tráfego sem origem.
- **Insights em texto:** um resumo do que priorizar, gerado a partir dos alertas e das anotações.
- **Cadastro de clientes:** sugestão automática da propriedade GA4 e do site do Search Console pelo domínio, pendências explicadas, importação e exportação por CSV.
- **Anotações:** migrações, trocas de tema, mudanças de tracking e campanhas viram marcadores nos gráficos.
- **Rotina diária:** backup semanal, coleta incremental, alertas e retenção, agendados no Windows e repetidos ao ligar ou desbloquear o PC se a execução das 07:00 foi perdida.
- **Busca rápida:** `Ctrl + K` abre qualquer cliente ou tela.

## Telas

| Visão geral | Cliente |
|---|---|
| <img src="docs/images/visao-geral.png" alt="Visão geral da carteira" width="420"> | <img src="docs/images/cliente.png" alt="Detalhe de um cliente" width="420"> |

| Alertas | Cadastro | Anotações |
|---|---|---|
| <img src="docs/images/alertas.png" alt="Alertas" width="280"> | <img src="docs/images/cadastro.png" alt="Cadastro de clientes" width="280"> | <img src="docs/images/anotacoes.png" alt="Anotações" width="280"> |

## Como funciona

```mermaid
flowchart LR
    subgraph Google
        GA4[GA4 Data API]
        GSC[Search Console API]
    end
    T[Agendador do Windows] --> R[rotina diária<br>src/run_daily.py]
    R --> C[coleta<br>src/collect.py]
    GA4 --> C
    GSC --> C
    C --> DB[(SQLite<br>data/dashboard.db)]
    R --> A[alertas e retenção]
    A --> DB
    DB --> API[API local FastAPI<br>127.0.0.1:8600]
    API --> UI[Interface web<br>HTML + Tailwind + ECharts]
```

| Camada | Arquivos | Papel |
|---|---|---|
| Autenticação | `src/auth.py` | Login OAuth no navegador; o token fica em `credentials/` e se renova sozinho. |
| Coleta | `src/collect.py`, `src/properties.py` | GSC (totais, páginas e consultas) e GA4 (sessões, conversões e receita por canal), com novas tentativas e registro de cada execução. |
| Banco | `src/db.py` | SQLite por padrão; todo o acesso passa por SQLAlchemy, então trocar para Postgres é só mudar `DATABASE_URL`. |
| Análise | `src/metrics.py`, `src/alerts.py`, `src/insights.py`, `src/portfolio.py` | Comparações de período, semáforo, alertas e textos de insight. |
| Rotina | `src/run_daily.py`, `src/rotina_se_pendente.py`, `src/backup.py`, `src/retention.py` | Backup, coleta, alertas e compactação do histórico. |
| API e telas | `src/api.py`, `src/api_data.py`, `web/` | API local (documentação em `/api/docs`) e interface sem CDN, que funciona offline. |

Os limites de alertas, as fontes obrigatórias e a retenção ficam em [`config.yaml`](config.yaml).

## Instalação

### Requisitos

- Windows 10 ou 11 (os atalhos e o agendamento usam PowerShell e o Agendador de Tarefas; o código Python roda em qualquer sistema)
- Python 3
- Node.js, só para compilar a interface uma vez
- Um projeto no Google Cloud com as APIs **Google Analytics Data**, **Google Analytics Admin** e **Search Console** ativadas e um cliente OAuth do tipo **App para computador**

### Passo a passo

```powershell
git clone https://github.com/duartelyncon/data-pulse.git
cd data-pulse

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env

cd web
npm install
npm run build
cd ..
```

Baixe o JSON do cliente OAuth no Google Cloud e salve como `credentials/client_secret.json`. A pasta `credentials/` já está no `.gitignore`.

### Primeiro uso

1. **Login:** `.\.venv\Scripts\python.exe src\auth.py` abre o navegador. Entre com a conta que tem acesso às propriedades dos clientes.
2. **Carteira:** cadastre os clientes pela tela **Cadastro**, ou importe um CSV no formato de [`clientes.exemplo.csv`](clientes.exemplo.csv). Para uma carga inicial automática, salve a planilha em `data/clientes.inicial.csv`; ela é lida só quando o banco está vazio.
3. **Vincular propriedades:** `.\.venv\Scripts\python.exe src\list_properties.py` mostra os casamentos encontrados pelo domínio; com `--apply` eles são gravados. Os casos ambíguos aparecem como pendência na tela Cadastro.
4. **Histórico:** `.\.venv\Scripts\python.exe src\collect.py --full-history` (ou `--backfill 90` para começar menor).
5. **Rotina diária:** `powershell -ExecutionPolicy Bypass -File .\scripts\agendar-tarefa.ps1` cria a tarefa no Agendador do Windows (padrão 07:00; use `-Hora 08:30` para mudar).

## Uso

| Ação | Como |
|---|---|
| Abrir o painel | Dois cliques em `scripts\iniciar-dashboard.bat`, ou `.\.venv\Scripts\python.exe src\api.py`, e acesse http://localhost:8600 |
| Rodar a rotina agora | Dois cliques em `scripts\rodar-coleta-agora.bat` |
| Coletar só um cliente | `src\collect.py --client loja-exemplo --backfill 30` |
| Coletar só uma fonte | `src\collect.py --source gsc` |
| Recalcular alertas | `src\alerts.py` |
| Compactar o histórico | `src\retention.py --build --verify --purge` |
| Documentação da API | http://localhost:8600/api/docs |

### Coleta

| Opção | Efeito |
|---|---|
| sem opção / `--days 7` | Incremental: garante os últimos N dias, reprocessa os dias recentes (GSC 5, GA4 3) e preenche lacunas. |
| `--backfill N` | Recoleta os últimos N dias. |
| `--full-history` | GSC dos últimos 16 meses e GA4 desde `collection.ga4_earliest_date`. |
| `--client slug` | Só esse cliente (pode repetir). |
| `--source ga4\|gsc` | Só uma fonte. |

A coleta é idempotente, um erro num cliente não interrompe os outros e cada execução fica registrada em `collection_log`.

### Status dos clientes

| Status | Coletado | Aparece nas análises |
|---|---|---|
| `active` | sim | sim |
| `pending` | não | não (a tela Cadastro mostra o que falta) |
| `inactive` | não, histórico mantido | não |

Um cliente só fica ativo com as fontes de `config.yaml` → `clients.required_sources` vinculadas (padrão: GA4 e GSC).

### Retenção

- `gsc_daily` e `ga4_daily` ficam completos.
- O detalhe diário de páginas e consultas fica nos últimos 180 dias (`retention.page_query_daily_days`); antes disso só o agregado semanal, com CTR recalculado e posição ponderada por impressões.
- O purge só apaga uma semana depois de conferir que cliques, impressões e número de itens batem com o diário.

## Desenvolvimento

```powershell
cd web
npm run watch:css    # recompila o Tailwind a cada alteração
```

- A interface é HTML e JavaScript sem framework; o CSS é gerado pelo Tailwind a partir de `web/src/app.css`.
- `npm run build` copia fontes, ícones e o ECharts para `web/static/`, que não é versionado.
- Para testar sem mexer no banco real, aponte `DATABASE_URL` para uma cópia e suba a API em outra porta com `DASHBOARD_API_PORT=8601`.

## Segurança

- **Nada sai da máquina** além das chamadas às APIs do Google. A API escuta só em `127.0.0.1`, e as rotas que gravam exigem o cabeçalho `X-Dashboard: 1`.
- **Credenciais, banco, logs, backups e planilhas reais ficam fora do Git** (`credentials/`, `data/`, `.env`, `clientes*.csv`; veja o [`.gitignore`](.gitignore)).
- **Verificador de segredos:** [`scripts/check_secrets.py`](scripts/check_secrets.py) bloqueia commits com chaves e tokens (Google, GitHub, AWS, chaves privadas), e-mails, caminhos absolutos da máquina e qualquer nome, domínio ou ID de cliente cadastrado no banco local. Ative o hook uma vez por clone:

  ```powershell
  git config core.hooksPath .githooks
  ```

  Também funciona com o framework [pre-commit](https://pre-commit.com) (`.pre-commit-config.yaml`) ou à mão: `python scripts/check_secrets.py --all`.
- Encontrou uma falha? Abra uma issue sem incluir dados sensíveis.

## Licença

Distribuído sob a licença MIT. Veja [`LICENSE`](LICENSE).

---

<div align="center">
<sub>Desenvolvido por <a href="https://github.com/duartelyncon">duartelyncon</a></sub>
</div>
