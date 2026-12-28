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
| **Coletas (mapa)** | ✅ Pronto | Cidade → mapa → lupa → recurso → zera o nível e sobe até o escolhido → BUSCAR → marcha; se não houver campo no nível, tenta os níveis abaixo. Ao terminar, volta à cidade e **hiberna** pelo tempo configurado; se ainda houver coleta em andamento, aguarda o retorno antes de mandar novas filas | Recursos marcados na aba Coletas + templates |
| **Coleta na cidade** | ✅ Pronto | Na cidade, reconhece as bolhas de recurso (milho/comida, tora/madeira, pedra, moeda/ouro) pelo **ícone dentro do cartão** — funciona tanto com o cartão bege quanto com o branco (as bolhas pulsam) — e toca **uma vez por tipo**: no jogo, 1 toque coleta todas as bolhas daquele recurso (validado ao vivo: 3 comidas, 2 pedras, 2 madeiras e 2 ouros sumiram, um tipo por toque). Redetecta ao fim de cada passada, só repete para o que ficou e nunca clica onde a bolha já sumiu. Não confunde com setas de upgrade, treino ou balões de texto; só age com a HUD da cidade (martelo/globo) e fora da tela de login | Módulo **Coleta cidade** ligado (novo padrão: ligado; aparece em **Bot → Central → Módulos**). Não precisa capturar template |
| **Aliança (ajuda)** | ✅ Pronto | No canto inferior direito, quando há ajuda pendente, aparece a bolha branca com o **aperto de mão** (Ajuda da Aliança) e um badge vermelho. O bot reconhece o aperto de mão pelo ícone (template embutido — não confunde com o badge vermelho do menu azul), toca **uma vez** e o jogo **ajuda todos os membros de uma vez** (toast “Você ajudou todos os membros.”); o widget some. Confirma pelo toast e/ou pelo desaparecimento do botão. Se o toque for engolido, repete uma vez; se não confirmar, **não** declara sucesso. Não abre painel nem procura “Ajudar tudo” (nessa versão o toque já ajuda todos) | Módulo **Aliança** ligado (novo padrão: ligado) e a conta estar em uma aliança. Não precisa capturar template |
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

## Multi-instância (modo sequencial por padrão)

No modo sequencial, o bot processa **uma instância por vez**:

1. abre a instância no LDPlayer (se estiver fechada) e espera o ADB/boot;
2. abre o Rise of Kingdoms; se aparecer **"Toque para Iniciar"**, toca para entrar;
3. roda uma rodada da instância (pop-ups, treino, coleta…);
4. **fecha a instância** no LDPlayer e passa para a próxima;
5. depois de todas, espera a hibernação configurada (`gather_hibernate_minutes`)
   com os emuladores fechados e recomeça a rodada.

Assim só existe **um emulador aberto por vez** — menos carga no PC e menos
chance de conflito. Funciona bem com PCs mais fracos e várias farms.

- **GUI:** **▶▶ Iniciar todas** roda todas as instâncias habilitadas nesse modo
  (uma por vez); **▶ Só esta** roda apenas a selecionada (também abre e fecha o
  emulador); **■ Parar** encerra o worker, fecha a instância atual e para.
- **CLI:** `python -m src.cli --run-all` usa o mesmo orquestrador sequencial;
  `--run <nome>` roda só uma; `--serve <nome> [--only tarefas] [--once]` é o
  worker de uma instância (`--once` encerra ao fim da rodada).
- Para voltar ao modo **paralelo** antigo (todos os emuladores abertos e um
  worker por instância ao mesmo tempo), use `"sequential_instances": false` no
  `config.json`.
- Tempo máximo de uma visita: `sequential_visit_timeout_s` (padrão 600 s).
- Cada instância continua rodando em **seu próprio processo worker** (`--serve`),
  preservando o isolamento de OpenCV/OCR/GIL entre instâncias.
- Cada instância precisa da sua própria calibração: selecione-a na GUI antes de
  marcar prédios/treino/filas. Instâncias sem calibração têm os módulos que
  dependem dela desligados automaticamente, com aviso no console.
- Crie/clone instâncias pelo **Multi-Instance do LDPlayer** ou
  `ldconsole copy --name Farm_2 --from 0`. O bot detecta `leidian0`, `leidian1`…
  e usa as portas ADB automáticas (5555, 5557, …).
- **Atenção:** o clone herda a conta logada na instância original. Troque para a
  conta desejada na instância clonada antes de rodar (cada conta em uma instância).
- O LDPlayer aguenta 2–4 instâncias por máquina; para mais, considere um PC por
  lote. Use a mesma resolução 1280×720 @ 240 dpi em todas.

---

## Interface

Visual de aplicativo moderno (tema escuro, sidebar de navegação, cartões e
console ao vivo). Assistente em 3 passos: **Instâncias → Jogo → Bot**.

No passo **Bot** (botão **Ir para o Bot →** no topo ou **Próximo →** duas vezes),
escolha a **FARM** no menu do topo e use as **abas principais**:
**Central · Treino · Construções · Coletas · Configuração**.

- **Central** — **Central de controle** e **Módulos**:
  - **Próximo passo** dinâmico: o que falta para o bot ficar pronto (ou "Tudo pronto — clique em ▶▶ Iniciar todas")
  - **▶▶ Iniciar todas** (modo sequencial: abre, roda e fecha uma instância por vez), **▶ Só esta** e **■ Parar**
  - **✨ Ativar recomendados**: liga em um clique os módulos seguros (Pop-ups, Coleta cidade, Aliança) e os que já têm pré-requisitos (Treino se há campos/templates, Coletas se há recursos marcados)
- **Módulos**: cards com status (Pronto/Parcial/Incompleto) de todos os módulos (Treino, Construções, Coletas, Coleta cidade, Hospital, Missões, VIP, Aliança, Pesquisa, Escoteiros, Bárbaros, Pop-ups)
  - **Pronto para rodar**: valida os pré-requisitos dos módulos ativos (farm selecionada, campos de treino, recursos de coleta, templates…) com ✔/⚠/✖. O botão **Verificar** escreve as pendências no console
- **Treino** — marcar os 4 campos, lugar vazio, tier por prédio, calibrar ícones T1–T5
- **Construções** — marcar Prefeitura, Academia, Hospital, Taverna, Campo de escoteiros etc.
- **Coletas** — marque **quais recursos** coletar (Comida, Madeira, Pedra, Ouro), o nível de cada um e os **minutos de hibernação** após a coleta. O bot não reenvia filas enquanto houver coleta em andamento (confere a lista **Tropas** antes de enviar)
- **Configuração** — Testar ADB, Ajustar 1280×720, Capturar template, Diagnóstico, Teste seco, Acordar tela
- Atalho **Ir para o Bot →** no topo, para pular os passos já configurados
- **Console ao vivo**: cada tap, status e erro — com nível, cor e filtro (veja abaixo)

> **Onde ficam as coletas?** Passo **Bot** → aba **Coletas** (no topo, ao lado de
> Treino/Construções/Configuração). A janela se ajusta à tela e o campo de
> hibernação aparece logo abaixo de Comida/Madeira/Pedra/Ouro. Em telas muito
> baixas, a aba rola internamente.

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
6. Aba **Coletas**: marque um ou mais **recursos** (Comida/Madeira/Pedra/Ouro) e o
   nível de cada um (1 a 12). O bot zera o nível antes de subir até o escolhido e,
   se não houver campo naquele nível, tenta os níveis abaixo até o 1. Defina
   também os **minutos de hibernação** após a coleta (0 = desligado).
7. Marque os módulos desejados e clique em **Iniciar**

### Hibernação / pausa entre rodadas

O valor fica no campo **"Hibernar por ___ minutos"** (aba **Coletas**) e em
`gather_hibernate_minutes` no `config.json` (padrão **10**; `0` desliga; máximo
720).

**No modo sequencial (padrão):** ao final da rodada de cada instância (coleta
enviada — ou coleta já em andamento), o worker encerra, o bot **fecha o
emulador** e passa para a próxima instância. Depois de todas, ele espera esses
minutos com os emuladores fechados e recomeça a rodada. Exemplo com 3 filas e 3
vagas: envia as 3 marchas e fecha; ao reabrir, se ainda estão coletando, não
reenvia e já fecha de novo — só manda novas filas quando as marchas retornarem.
Com `0`, não espera entre rodadas (reabre e confere em seguida).

**Não reenvia o que já está coletando:** antes de coletar, o bot confere a lista
**Tropas** (botão azul do widget de marchas, canto superior direito). Se houver
qualquer marcha com status **Coleta** / **A caminho de coletar** — detectado por
OCR e também pelas barras verdes de progresso — ele **não envia novas filas**.
No modo sequencial, a rodada termina e o emulador é fechado; na rodada seguinte
ele confere de novo. Quando não há mais coleta ativa, envia as filas configuradas
novamente. Assim é seguro deixar, por exemplo, 3 filas com 3 vagas: o bot espera
as marchas retornarem em vez de mandar recursos repetidos.

**No modo paralelo (`"sequential_instances": false`):** o worker dorme X minutos
após a coleta com o emulador aberto (comportamento antigo) e também não reenvia
enquanto houver coleta ativa; com `0`, verifica no ciclo normal (`idle_sleep_s`).

O botão **Parar** interrompe a rodada/hibernação na hora, encerra o worker e
fecha a instância atual. O valor é lido quando o worker inicia: depois de mudar
o campo, clique em **Parar** e **Iniciar** novamente para valer na próxima
rodada.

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
- Módulos que não precisam de template do usuário: `popups`, `city_collect` (ícones das bolhas embutidos), `alliance` (aperto de mão embutido), `barbarians`, `gather`.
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
python -m src.cli --run-all         :: instâncias habilitadas, uma por vez (abre → roda → fecha)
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
  "gather_hibernate_minutes": 10,
  "sequential_instances": true,
  "sequential_visit_timeout_s": 600,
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

Cada instância roda em um worker (`InstanceWorker`). No **modo sequencial**
(padrão), o orquestrador (`src/engine/sequential.py`) abre uma instância, inicia
o worker dela em **seu próprio processo** (`--serve <nome> --once`), espera a
rodada terminar, fecha o emulador e passa para a próxima; ao fim de todas, espera
a hibernação e recomeça. No modo paralelo (`sequential_instances: false`), todos
os workers rodam ao mesmo tempo (em processos separados; instância única em
thread). Prioridade: **pop-ups/captcha → cidade (hospital, coleta, upgrade,
pesquisa, treino, missões, VIP, aliança) → mapa (escoteiros, coletas, bárbaros)**.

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

## Distribuição (executável / vender)

Para gerar um app portátil que não exige Python instalado:

```bat
build.bat
```

Usa PyInstaller (`rokbot.spec`) e gera um **arquivo único**: `RoKBot.exe` na raiz
do projeto (onefile, sem console). O `config.json`, `captures\` e `logs\` ficam ao
lado do `.exe`; templates, ícone e dados ficam embutidos no próprio executável.

Para gerar o **pacote pronto para enviar** (zip com exe, guia rápido, README,
licença e config de exemplo):

```bat
build.bat
python tools\make_release.py
```

Isso cria `release\RoKBot_v1.1_win64.zip`. O guia rápido é o `COMECE_AQUI.txt`.
A pasta `release\` é ignorada pelo git.

Checklist para entregar a um amigo/cliente:

- envie o `release\RoKBot_v1.1_win64.zip` (ou só o `RoKBot.exe`)
- LDPlayer 9 instalado, instância **1280×720 @ 240 dpi**, RoK em PT-BR
- Tesseract OCR 5.x instalado (recomendado: captcha e leitura da lista de marchas)
- abrir o `RoKBot.exe` → **Diagnóstico** na GUI → marcar campos → **Iniciar**
- licença em `LICENSE` (proprietária; ajuste conforme sua política de venda)

> **Importante:** o `.exe` usa o `config.json` que fica **ao lado dele**. Junto ao
> código, isso é o próprio `C:\rok-bot\config.json` (mesma calibração do
> `python main.py`). Numa instalação limpa (só o exe), o `config.json` é criado
> sozinho à primeira execução. O `build.bat` não apaga a config nem as capturas.
> Todos os subprocessos (ADB, ldconsole, workers e OCR) rodam **escondidos**
> (`CREATE_NO_WINDOW`), sem janelas de console piscando.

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
| Bot não fecha popup de evento/loja | X cinza/dourado fora da faixa do detector antigo | Popups de evento/loja (forja, oferta) são fechados com o **back do Android** — o bot não clica em X/botões de compra nesses painéis. Se persistir, veja `logs/popup_persistiu_*.png` e o **Teste seco** |
| Popup de forja/loja tocava em "comprar gemas" | X por cor/forma errava o alvo dentro do painel | Corrigido: para painel promocional o bot usa só o back do Android; `clear_ui` também prefere o back nesses casos |
| Treino rodava com a vista do mapa | `prepare_city_view` pulava o retorno à cidade quando `gather` estava ligado | Corrigido: `prepare_city_view` sempre garante a cidade e `TrainTask` confirma `is_in_city` antes de treinar (volta pelo castelo) |
| 2ª/3ª fila de coleta "buga" e volta para a cidade | Conta sem vaga de marcha ou sem tropa suficiente: o botão MARCHAR fica desabilitado | Não é bug: o bot detecta, avisa "sem tropas/marcha livre; cancelando as filas restantes", fecha o painel com o back e volta à cidade. Aumente as vagas de marcha (Prefeitura/Centro de Aliança) ou reduza as filas. O `_open_search` também foi corrigido: se o painel de busca não abrir, reclica a lupa (até 3 tentativas) e retorna falha em vez de clicar às cegas no mapa |
| Treino fica em IDLE com "condição ainda não pronta" | Falso positivo de overlay na cidade (`blue_panel` em tela escura/azulada ou convite de aliança detectado com botões azuis soltos) | Corrigido: `blue_panel` exige azul vivo; o convite de aliança exige os 2 botões colados e da mesma altura; o OCR não casa mais tokens de 1 letra com "prefeitura". Se continuar, rode `python -m src.cli --probe` e veja a linha `Tela:` |
| Janelas do ADB piscando ao rodar o `.exe` | Subprocessos sem `CREATE_NO_WINDOW` | Corrigido: todos os subprocessos (ADB, ldconsole, workers e OCR) rodam escondidos |
| Treino "roda duas vezes" e depois vai para a coleta | Não é treino duplicado: o ciclo seguinte reabre os 4 campos só para confirmar "já treinando" (`ícone >>`) | Agora o Treino tem **cooldown de 180s** (`task_cooldowns_s` no config) e o "desmarcar" checa a seleção só perto do campo — o 2º ciclo não reabre os campos e a coleta roda em seguida |
| REUNIR não reconhecido / BUSCAR retry clica errado | `find_search_buscar` (cor) pegava o botão **REUNIR** em ~0.68w como se fosse BUSCAR (faixa antiga até 0.70w); o retry abria "Novas tropas" e o REUNIR sumia | Corrigido: BUSCAR só é aceito na faixa central (0.38–0.62w). Pós-BUSCAR o bot vai direto ao REUNIR por template (validado ao vivo: score 0.81 em 931,478) e envia a marcha |
| Quero escolher os recursos coletados / pausar após coletar | Antes a aba Coletas tinha 5 "filas" genéricas e não havia pausa pós-coleta | Agora a aba **Coletas** tem um cartão por recurso (Comida/Madeira/Pedra/Ouro) com nível 1–12 e o campo **Hibernar por ___ minutos** (`gather_hibernate_minutes`, padrão 10, 0 desliga). O worker volta à cidade e dorme o tempo configurado antes de retomar |
| 1ª fila de coleta falha em "painel de busca não abriu" logo depois de abrir o mapa | A HUD do mapa demora a aparecer após o clique; o bot assumia o mapa quando o martelo sumia, mesmo sem lupa/castelo na tela. Aí a coleta tocava no layout da lupa (60,541), que **na cidade cai sobre o botão do martelo** | Corrigido: `go_map` só declara o mapa aberto com sinal REAL e ESTRITO da HUD (lupa por template >=0.75 ou botão castelo); espera até 90 s no boot a frio e, se não confirmar, retorna falha e tenta de novo no próximo ciclo — nunca "assume". O fallback de layout da lupa continua em (60,541), mas `_open_search` e a checagem de marchas ativas só agem com o mapa confirmado; o match folgado (0.68) foi removido porque casava com o martelo na cidade |
| 2ª instância/emulador lento: BUSCAR "não fecha" e o bot clica em lugar errado | O retry do BUSCAR re-detectava o botão por cor e achava um blob azul errado (ex.: 520,561); o painel pode levar mais de 1,5 s para fechar (ou ficar aberto quando não há campo no nível) | Agora o bot espera o painel fechar (até 4 s, depois +3 s) e, se precisar, reclicla no MESMO ponto validado do BUSCAR. O Marchar também ganhou mais tolerância (6,5 s) em instâncias lentas |
| Depois de hibernar, o bot reenviava as filas que já estavam coletando | O worker rodava a coleta de novo sem consultar as marchas ativas do jogo; ao liberar uma vaga, mandava outro recurso repetido | Corrigido: antes de enviar, o bot **confirma o mapa**, abre a lista **Tropas** e procura **Coleta/A caminho de coletar** (OCR + barras verdes de progresso). Se houver coleta ativa, não envia e a rodada termina (no modo sequencial o emulador é fechado; no paralelo o worker hiberna de novo pelos X minutos). O widget de marchas só é tocado com o mapa confirmado. Validado ao vivo com 3/3 coletando: não enviou → fechou/hibernou → revalidou |
| O bot clicava no **ícone de diagnóstico de rede** (topo-direita) em vez de "Toque para Iniciar" | O OCR não lê "Toque para Iniciar" (texto claro sobre cenas animadas). A preparação achava que já era cidade e o worker rodava as tarefas no login; a checagem de "marchas ativas" confundia o céu azul/ícone de rede com o widget de marchas (1180,143) e tocava ali | Corrigido: a tela de login é detectada por um **template visual** do texto (`assets/pt/login_start.png`, recorte real 1280x720; score 0.59–1.0 no login e ≤0.43 na cidade/loading) e o toque usa o ponto do próprio texto (~640,606). A preparação e o worker (a cada ciclo) tocam em "Toque para Iniciar" antes de qualquer tarefa. O widget de marchas agora exige forma/tamanho/posição do botão real (27×28 px, preenchimento ~0,97, perto de 1179,147) e só é tocado no mapa. Validado ao vivo: "Tela de login — toquei em 'Toque para Iniciar' (641,606)" → "Entrou no jogo" |
| No boot a frio o jogo ainda estava em "Carregando X%" e a coleta falhava | A barra de loading quase vazia (ex.: 11%) não era reconhecida pela visão | Corrigido: a preparação sequencial e o worker leem "Carregando/Loading" por OCR (sem confundir com o chat da cidade), esperam o jogo carregar e dão 7 s para estabilizar depois de abrir o emulador; o mapa também ganhou espera real de HUD (até 90 s) e o worker tem timeout de ADB de 20 s |
| As bolhas de recurso da cidade não são coletadas | O módulo **Coleta cidade** está desligado em **Bot → Central → Módulos** (ou a tela não é a cidade / está com painel aberto) | Ligue o módulo (novo padrão: ligado). Ele só age com a HUD da cidade (martelo/globo), lê as bolhas pelo ícone (cartão bege ou branco) e toca uma vez por tipo — no jogo, um toque coleta todas as bolhas do mesmo recurso. Se o jogo mudar os ícones numa atualização, substitua os arquivos `src/assets/pt/city_bubble_food.png`, `city_bubble_wood.png`, `city_bubble_stone.png`, `city_bubble_gold.png` (recortes do ícone com fundo transparente/máscara) |
| O bot não ajuda a aliança — ou tocava no menu azul em vez do aperto de mão | O detector antigo pegava **qualquer badge vermelho** no canto inferior direito (inclusive o “...”/“51” do menu azul) e ainda declarava sucesso sem verificar; o widget de ajuda só aparece quando há ajuda pendente | Corrigido: o bot reconhece o **aperto de mão** por template embutido (`src/assets/pt/alliance_help_button.png`), toca no centro do botão e confirma pelo toast “Você ajudou todos os membros.” (OCR) e/ou pelo desaparecimento do widget. Se o toque não registrar, repete uma vez; se não confirmar, avisa e **não** marca como enviada. O template `alliance_help` do usuário não é mais necessário. Se o ícone mudar numa atualização, substitua `alliance_help_button.png`. Sem ajuda pendente o módulo fica quieto (“condição ainda não pronta”) |
| Instância some da lista | `ldconsole` ainda inicializando | Clique **Atualizar status**; o bot também tenta `list2` e `list` e lê `vms/config` |
| Porta ADB diferente | Instância customizada | Use `adb_serial_overrides` no `config.json` |
| O bot fechou o LDPlayer e abriu outra instância sozinho | É o **modo sequencial** (padrão): uma instância por vez | Normal: ao final da rodada de cada farm o emulador é fechado; depois de todas, o bot espera a hibernação e recomeça. Para manter todos abertos, use `"sequential_instances": false` no `config.json` |
| No boot a frio o jogo ainda estava em "Carregando X%" e a coleta falhava | A barra de loading quase vazia (ex.: 11%) não era reconhecida pela visão | Corrigido: a preparação sequencial lê "Carregando/Loading" por OCR, espera o jogo carregar e dá 7 s para estabilizar depois de abrir o emulador; também aumentou a espera pela HUD do mapa/lupa |
| `Nenhuma instância LDPlayer` | Emulador fechado ou sem instância | Abra o LDPlayer 9 e crie uma instância |
| Templates não batem | Resolução diferente de 1280×720 | **Ajustar 1280×720** na GUI |
| `RoK não instalado` | Pacote ausente na instância | Instale pela Play Store do emulador |
| Bot não pausa no captcha | Sem template e OCR desligado | Instale o Tesseract ou capture `captcha` |
| Cliques deslocados | Escala DPI do Windows | A GUI já tenta `SetProcessDpiAwareness`; rode em 100% |
