# RoK Bot — LDPlayer

Bot Windows para **Rise of Kingdoms** no **LDPlayer 9**, via ADB + visão computacional
(OpenCV / OCR). Não injeta memória no jogo e **não resolve captcha**: se aparecer
verificação, a instância pausa até você resolver.

> Automatizar RoK quebra o ToS da Lilith. Use por sua conta e risco.

---

## Início rápido (primeira vez)

```bat
iniciar.bat          :: instala dependências (1ª vez) + diagnóstico + abre a GUI
```

Ou passo a passo:

```bat
install.bat          :: instala as dependências
python main.py       :: abre a GUI
```

Atalhos: `diagnostico.bat`, `teste-seco.bat`, `listar-instancias.bat`.

Antes de tudo, rode o diagnóstico — ele diz exatamente o que está faltando:

```bat
python -m src.cli --doctor
```

O checklist verifica Python, `adb.exe`, `ldconsole.exe`, instâncias do LDPlayer,
resolução 1280×720, se o RoK está instalado, Tesseract OCR e os templates do jogo.
Ele também está disponível dentro da GUI: **Configuração → Diagnóstico**.

### Setup do LDPlayer (obrigatório)

1. Instale o [LDPlayer 9](https://www.ldplayer.net/) e crie uma instância (ex.: `Farm_1`)
2. Resolução **paisagem 1280×720**, DPI **240**
3. ADB ativo (o bot usa `C:\LDPlayer\LDPlayer9\adb.exe` por padrão)
4. RoK instalado **fora do tutorial**, em português ou inglês
5. Janela do jogo aberta e visível

Na GUI, **Ajustar 1280×720** alinha a janela ao ADB. Se a resolução estiver errada,
os templates não batem.

---

## O que o bot faz hoje

| Módulo | Status | Como funciona | Pré-requisito |
|--------|--------|---------------|---------------|
| **Treino** | ✅ Pronto | Templates + pontos marcados; seleciona tier T1–T5 | Marcar 4 campos na aba Treino |
| **Coletas (mapa)** | ✅ Pronto | Cidade → mapa → lupa → recurso → zera o nível e sobe até o escolhido → BUSCAR → marcha; se não houver campo no nível, tenta os níveis abaixo | Filas na aba Coletas + templates |
| **Coleta na cidade** | ✅ Pronto | Bolhas de recurso por cor | — |
| **Aliança (ajuda)** | ✅ Pronto | Badge de ajuda por cor | — |
| **Pop-ups** | ✅ Pronto | Fecha X por **forma** (cinza/branco/dourado/vermelho), cor ou template; reconhece popup de evento/loja | `close` opcional |
| **Construções (Prefeitura)** | ⚠️ Parcial | Seta de nível + cadeia de "Ir" | Marcar Prefeitura (template `upgrade` opcional) |
| **Hospital** | ⚠️ Parcial | Badge de feridos por cor | Melhor com `heal`/`hospital_wounded` |
| **Missões** | ⚠️ Parcial | Badge vermelho lateral | Melhor com `quest`/`daily_quest` |
| **VIP / Taverna** | ⚠️ Parcial | Heurística de cor + prédios marcados | Templates `vip_chest`/`tavern_*` |
| **Bárbaros** | ⚠️ Parcial | Cliques por posição do painel | Template `search_barbarian` |
| **Pesquisa** | ⚠️ Parcial | Clica Academia e chuta slots | Marcar Academia + template `research` |
| **Escoteiros** | ❌ Incompleto | Recusa rodar sem template | `scout`/`explore` + marcar campo |
| **Captcha** | ⚠️ Detecção | Templates **ou** OCR de fallback (precisa do Tesseract) | Capture `captcha`/`verify` para mais confiabilidade |

Na GUI você liga/desliga qualquer módulo pelos checkboxes **Módulos**. O bot só
desliga automaticamente o que não tiver pré-requisito nesta sessão (ex.: Treino
sem campo marcado) e avisa no console.

---

## Interface

Visual de aplicativo moderno (tema escuro, sidebar de navegação, cartões e
console ao vivo). Assistente em 3 passos: **Instâncias → Jogo → Bot**.

No passo **Bot**:

- **Farm**: selecione a instância/configuração de conta
- **Módulos**: checkboxes de todos os módulos (Treino, Construções, Coletas, Hospital, Missões, VIP, Aliança, Pesquisa, Escoteiros, Bárbaros, Pop-ups)
- **Abas**:
  - **Treino** — marcar os 4 campos, lugar vazio, tier por prédio, calibrar ícones T1–T5
  - **Construções** — marcar Prefeitura, Academia, Hospital, Taverna, Campo de escoteiros etc.
  - **Coletas** — filas de coleta (recurso + nível)
  - **Configuração** — Testar ADB, Ajustar 1280×720, Capturar template, Diagnóstico, Teste seco, Acordar tela
- **Pronto para rodar**: painel que valida os pré-requisitos dos módulos ativos
  (farm selecionada, campos de treino, filas de coleta, templates…) com ✔/⚠/✖.
  O botão **Verificar** escreve as pendências no console.
- **Console ao vivo**: cada tap, status e erro — com nível, cor e filtro (veja abaixo)

### Console e diagnóstico de falhas

Cada linha do console recebe um nível automático e um ícone:

| Ícone | Nível | Cor | Exemplo |
| --- | --- | --- | --- |
| ✖ | erro | vermelho com fundo | `Falha ao conectar no ADB` |
| ⚠ | aviso | âmbar com fundo | `Ainda aguardando a tela carregar` |
| ✔ | ok | verde | `Conexão online` |
| • | info | azul | `tap 120,340` |
| ★ | destaque | dourado | `Bot iniciado — tarefas: popups, treino` |

- **Filtro** `Tudo / Erros / Avisos` mostra só o que interessa quando algo quebra.
- **Busca** por texto filtra por farm, módulo ou mensagem (ex.: `Farm_1`).
- **Contadores** no cabeçalho (`✖ 2 erro(s) · ⚠ 1 aviso(s)`) e pill de alerta na barra
  superior assim que aparece a primeira falha.
- **Exportar** grava todas as linhas em `logs/console_export_<data>.txt`.
- No disco: `logs/console.log` (tudo) e `logs/errors.log` (só erro/aviso) — mande
  esse arquivo junto com um print quando for reportar um problema.
- **Diagnóstico de popup falso**: quando o bot acha que há um popup, o console
  mostra qual detector disparou, ex. `clear_ui: overlay detectado por 'parchment'`.
  Se isso aparecer com o jogo **no mapa**, envie a linha junto do print — ela diz
  exatamente qual heurística precisa ser ajustada.
- **Zona de eventos protegida**: cliques de "fechar" na faixa superior da tela só
  acontecem se houver um painel detectado ou fundo claro em volta. Assim o bot não
  abre a loja/evento ao tentar fechar um popup.

### Fluxo recomendado

1. `python -m src.cli --doctor` → corrija o que ele apontar
2. `python -m src.cli --probe` → confira se a visão reconhece a tela
3. Abra a GUI e selecione a farm
4. Aba **Treino**: marque os 4 campos e um lugar vazio
5. Aba **Construções**: marque a Prefeitura (e Academia/Hospital/Taverna se for usar)
6. Aba **Coletas**: crie as filas (recurso + nível de 1 a 12). O bot zera o nível
   antes de subir até o escolhido e, se não houver campo naquele nível, tenta os
   níveis abaixo até o 1.
7. Marque os módulos desejados e clique em **Iniciar**

---

## Testar um módulo por vez (CLI)

Cada módulo pode ser executado sozinho, com o checklist do que ele precisa antes
de tocar na tela:

```bash
python -m src.cli --module gather          # pré-requisitos + 1 execução
python -m src.cli --module train Farm_1    # em uma instância específica
python -m src.cli --module upgrade         # mostra ✖ do que falta calibrar
```

Saída típica:

```
== Módulo upgrade (Sobe prédios) ==
Pré-requisitos:
  ✖ Prefeitura marcada — Marque a Prefeitura na aba Construções.

BLOQUEADO — corrija os itens ✖ acima e rode de novo.
```

- `✔` pronto · `⚠` funciona, mas fica menos confiável · `✖` impede o módulo de rodar.
- Módulos sem template: `popups`, `city_collect`, `alliance`, `barbarians`, `gather`.
- Módulos que precisam de calibração/template: `train`, `upgrade`, `research`, `heal`,
  `scout`, `vip_tavern` (o comando diz exatamente o que falta).
- No bot rodando, o console mostra o mesmo motivo quando um módulo fica parado:
  `… Pesquisa (Academia): Template research: Capture o botão PESQUISAR…`

## Teste módulo a módulo

Cada módulo tem uma issue com checklist de aceite (label `modulo`). Teste um por vez
e marque o que funcionou; se falhar, comente no issue com print do jogo e do console.

| Módulo | Issue |
|---|---|
| Pop-ups | [#6](https://github.com/codewaveoficial/rok-bot/issues/6) |
| Hospital | [#7](https://github.com/codewaveoficial/rok-bot/issues/7) |
| Coleta cidade | [#8](https://github.com/codewaveoficial/rok-bot/issues/8) |
| Construções | [#9](https://github.com/codewaveoficial/rok-bot/issues/9) |
| Pesquisa | [#10](https://github.com/codewaveoficial/rok-bot/issues/10) |
| Treino | [#11](https://github.com/codewaveoficial/rok-bot/issues/11) |
| Missões | [#12](https://github.com/codewaveoficial/rok-bot/issues/12) |
| VIP / Taverna | [#13](https://github.com/codewaveoficial/rok-bot/issues/13) |
| Aliança | [#14](https://github.com/codewaveoficial/rok-bot/issues/14) |
| Coletas (mapa) | [#15](https://github.com/codewaveoficial/rok-bot/issues/15) |
| Escoteiros | [#16](https://github.com/codewaveoficial/rok-bot/issues/16) |
| Bárbaros | [#17](https://github.com/codewaveoficial/rok-bot/issues/17) |

Checklist geral: [#18](https://github.com/codewaveoficial/rok-bot/issues/18).

---

## Templates

Os templates ficam em `src/assets/pt/` (jogo em português) ou `src/assets/en/`
(inglês — **ainda vazio**, contribuições são bem-vindas).

**Críticos** (sem eles parte do HUD fica cega):

| Template | Para que serve |
|----------|----------------|
| `close` | Fechar painéis/modais |
| `confirm` | Confirmar diálogos |
| `claim` | Reivindicar recompensas |
| `upgrade` | Botão APRIMORAR |
| `search` | Busca do mapa |
| `gather` / `march` | Coletar e enviar marcha |
| `alliance_help` | Ajuda de aliança |
| `quest` | Missões |
| `heal` | Hospital |
| `map_button` / `city_button` | Navegação cidade↔mapa |

**Opcionais por módulo:** `captcha`, `verify`, `verification`, `research`, `scout`,
`explore`, `hospital_wounded`, `daily_quest`, `chapter_quest`, `vip_chest`,
`tavern_chest`, `tavern_open`, `search_barbarian`.

Para capturar: **Configuração → Capturar template** (ou `python -m src.cli --screenshot`
e recorte no editor). Salve em `src/assets/<pt|en>/<nome>.png` na resolução do
emulador (1280×720). Guia rápido: `src/assets/pt/LEIA-ME.txt`.

> Sem template de verificação, o bot usa **OCR** para detectar a tela de captcha.
> Com o template capturado a detecção fica mais rápida e confiável.

---

## CLI

```bat
python -m src.cli --doctor          :: checklist do primeiro uso
python -m src.cli --doctor --quick  :: diagnóstico sem ADB/instâncias
python -m src.cli --list            :: instâncias LDPlayer + online/offline
python -m src.cli --start Farm_1     :: liga a instância e espera o ADB
python -m src.cli --screenshot      :: captura a primeira instância online
python -m src.cli --probe           :: teste seco: o que a visão enxerga (sem clicar)
python -m src.cli --run Farm_1      :: roda o worker até IDLE (180s)
```

---

## Configuração

O `config.json` é gerado automaticamente na primeira execução com os caminhos do
LDPlayer. Chaves principais:

```json
{
  "emulator": "ldplayer",
  "adb_path": "C:\\LDPlayer\\LDPlayer9\\adb.exe",
  "ldplayer_path": "C:\\LDPlayer\\LDPlayer9",
  "game_language": "pt",
  "recommended_width": 1280,
  "recommended_height": 720,
  "recommended_dpi": 240,
  "match_threshold": 0.82,
  "tasks": { "popups": true, "train": true },
  "modules": { "train": { "use_zoom": false }, "upgrade": { "use_zoom": true } }
}
```

Por instância (`leidian0`, …): pontos de prédios, campos de treino, `empty_click`,
personagens, filas de coleta. Exemplo comentado: `config.example.json`.

Se o ADB do LDPlayer usar outra porta, defina `adb_serial_overrides`:

```json
"adb_serial_overrides": { "leidian0": "127.0.0.1:5555" }
```

---

## Arquitetura

```
LDPlayer (ADB) → screenshot RGB → OpenCV / OCR → tarefas → tap (ADB ou Win32)
                                      ▲                          │
                                      └────── GUI (CustomTkinter) ─┘
```

Cada instância roda em um worker (thread). Prioridade: **pop-ups/captcha →
cidade (hospital, coleta, upgrade, pesquisa, treino, missões, VIP, aliança) →
mapa (escoteiros, coletas, bárbaros)**.

```
main.py / run.bat     → sobe a GUI
src/adb/              → LDPlayer, ADB, input Win32
src/vision/           → matcher, OCR, detecção de captcha, visão por módulo
src/tasks/            → uma task por módulo (BaseTask.can_run/run)
src/engine/           → worker, módulos, personagens
src/gui/              → CustomTkinter (assistente + abas)
src/planner/          → tabela de pré-requisitos da Prefeitura
src/doctor.py         → diagnóstico compartilhado (CLI + GUI)
tests/                → testes unitários sem emulador
```

---

## Desenvolvimento

```bat
python -m pip install -r requirements-dev.txt
pytest
ruff check src tests main.py
```

Os testes cobrem config, módulos, personagens, planner, matcher sintético,
inventário de templates, detector de verificação e detector de X por forma —
**sem emulador e sem Windows**.
O CI roda os mesmos testes em Linux a cada push.

---

## Não faz (de propósito)

- Tutorial inicial
- Resolver captcha com serviço pago
- Injeção no processo / bypass de anti-cheat
- KvK, rallies e eventos complexos
- Módulo "Paz" (ainda não implementado)

---

## Solução de problemas

| Sintoma | Causa provável | Ação |
|---------|----------------|------|
| `adb.exe não encontrado` | LDPlayer em outra pasta | O bot tenta detectar sozinho; se falhar, ajuste `ldplayer_path`/`adb_path` |
| `instância offline` | ADB desligado no emulador | Nas configurações do LDPlayer, ative **ADB debug** (conexão local); o bot agora espera até 2 min pelo boot |
| Tela preta ao abrir o LDPlayer | Bloqueio de tela do Android/emulador | O bot detecta o frame preto e envia WAKEUP/MENU/swipe + `dismiss-keyguard`; se persistir, use **Acordar tela** na GUI ou desbloqueie manualmente |
| Bot não fecha popup de evento/loja | X cinza/dourado fora da faixa do detector antigo | Agora o bot acha o X por **forma** e reconhece o painel de promoção; se ainda assim travar, veja `logs/popup_sem_x_*.png` e o **Teste seco** (linha `X (forma)`) |
| Instância some da lista | `ldconsole` ainda inicializando | Clique **Atualizar status**; o bot também tenta `list2` e `list` e lê `vms/config` |
| Porta ADB diferente | Instância customizada | Use `adb_serial_overrides` no `config.json` |
| `Nenhuma instância LDPlayer` | Emulador fechado ou sem instância | Abra o LDPlayer 9 e crie uma instância |
| Templates não batem | Resolução diferente de 1280×720 | **Ajustar 1280×720** na GUI |
| `RoK não instalado` | Pacote ausente na instância | Instale pela Play Store do emulador |
| Bot não pausa no captcha | Sem template e OCR desligado | Instale o Tesseract ou capture `captcha` |
| Cliques deslocados | Escala DPI do Windows | A GUI já tenta `SetProcessDpiAwareness`; rode em 100% |
