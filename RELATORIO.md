# Relatório técnico — `rok-bot`

**Branch:** `arena/78723ffa-rok-bot` (base `15bbc63`) · **Data:** 2026-12-26
**Escopo:** auditoria estática completa do código, assets, configuração, GUI, testes e documentação.

---

## 0. Atualização — correções aplicadas nesta sessão (2026-12-26)

Os bloqueadores P0 identificados abaixo **já foram corrigidos** no branch:

| Item | Status | O que foi feito |
|---|---|---|
| P0-1 GUI desligava `upgrade`/`research`/`barbarians` | ✅ | `_persist_module_flags` agora espelha os checkboxes reais; nenhum módulo é forçado a `False`. |
| P0-2 Sem interface para marcar prédios | ✅ | Aba **Construções** reativada com "Marcar prédios", "Marcar campo de treino" e "Limpar marcas". |
| P0-3 Templates críticos ausentes | ⚠️ | Inventário centralizado (`src/vision/inventory.py`), lista de captura ampliada e fallback **OCR** para verificação/captcha. Os PNGs continuam dependendo de captura no jogo. |
| P0-4 `config.json` nascia apontando para BlueStacks | ✅ | Primeiro uso gera `DEFAULTS` do LDPlayer; migração de configs legados + autodetecção da pasta do LDPlayer. |
| P0-5 CLI BlueStacks-only | ✅ | CLI reescrita para LDPlayer (`--list`, `--screenshot`, `--run`, `--doctor`, `--probe`). |
| P0-6 Zoom inconsistente (upgrade/pesquisa) | ✅ | As tasks agora respeitam `module_use_zoom`; worker simplificado. |
| P0-7 `win_input` quebrava import fora do Windows | ✅ | `windll` carregado sob demanda; módulo importável em Linux/CI. |
| P0-8 Sem testes/CI/lint | ✅ | 49 testes unitários, `pyproject.toml`, `requirements-dev.txt` e GitHub Actions (ruff + pytest). |

**Ferramentas novas para o primeiro teste:** `python -m src.cli --doctor` (checklist),
`python -m src.cli --probe` / botão **Teste seco** (o que a visão enxerga sem clicar),
botão **Diagnóstico** na GUI e aba **Construções** funcionando.

---

## 1. Resumo executivo

O projeto é um bot Windows para **Rise of Kingdoms** no **LDPlayer 9**, controlado por **ADB + visão computacional** (OpenCV/OCR), com interface em **CustomTkinter**. O código é funcional e bem organizado em camadas, mas estava **fortemente concentrado em 2 módulos** (Treino e Coletas). Os outros 11 módulos existiam no código, porém **não eram operáveis pelo usuário final** — por falta de templates, por falta de interface de calibração, ou porque a própria GUI os desligava (corrigido nesta sessão; ver seção 0).

### 1.1 Nota por área

| Área | Nota | Situação real |
|---|---|---|
| **Treino** | 9/10 | Pronto. Templates PT completos, aba própria, seleção de tier T1–T5, detecção de painel. |
| **Coletas (mapa)** | 7/10 | Fluxo completo implementado (844 linhas) + templates PT. Falta validação ao vivo e simplificação. |
| **Coleta na cidade** | 8/10 | Funciona por cor (bolhas), sem depender de template. |
| **Aliança (ajuda)** | 7/10 | Funciona por badge de cor. Sem template. |
| **Pop-ups** | 6/10 | Funciona por layout/cor; template `close` ausente. |
| **Upgrade / Prefeitura** | 4/10 → 6/10 | Task pronta; **interface de marcação reativada** e a GUI não força mais `upgrade = False` (corrigido). |
| **Pesquisa (Academia)** | 1/10 | Template `research` inexistente → `can_run()` sempre `False`. Nunca roda. |
| **Hospital** | 4/10 | Só fallback por cor; templates `heal`/`hospital_wounded` ausentes. |
| **Missões** | 3/10 | Só badge vermelho por cor; 3 templates ausentes. |
| **VIP / Taverna** | 3/10 | Só heurística de cor; 3 templates ausentes. |
| **Escoteiros** | 0/10 | Recusa-se a rodar sem template (`scout`/`explore`) — e não existem. |
| **Bárbaros** | 2/10 | Cliques por coordenadas fixas; sem template; GUI força `barbarians = False`. |
| **Captcha / verificação** | 0/10 | **Não detecta** — os 3 templates (`captcha`, `verify`, `verification`) não existem. |
| **Multi-instância / personagens** | 7/10 | Implementado e persistido; sem testes. |
| **GUI** | 5/10 → 7/10 | Wizard bonito; agora são 4 abas (Treino, **Construções**, Coletas, Configuração) e os módulos são dinâmicos (corrigido). |
| **Engenharia (testes/CI/lint)** | 2/10 | **Zero testes automatizados**, sem CI, sem lint, sem `pyproject.toml`. |

### 1.2 Os 5 bloqueadores reais

1. **A GUI desliga 3 módulos sozinha.** `_persist_module_flags()` escreve `tasks["upgrade"] = False`, `tasks["research"] = False` e `tasks["barbarians"] = False` **toda vez** que sincroniza a config (`src/gui/app.py:1399-1410`). Mesmo editando `config.json` à mão, abrir a GUI e mexer em qualquer módulo apaga a configuração.
2. **Não existe interface para marcar prédios.** `_build_buildings_module()` (`src/gui/app.py:974`) **nunca é chamado**; só 3 abas são construídas (`app.py:433-440`). Sem `building_points`, Upgrade, Pesquisa, VIP e Escoteiros não têm onde clicar.
3. **8 dos 11 templates "críticos" não existem** em `src/assets/pt/` (`close`, `confirm`, `claim`, `upgrade`, `search`, `alliance_help`, `quest`, `heal`) e **`src/assets/en/` está 100% vazio**. O detector de captcha, em particular, fica cego.
4. **`config.json` nasce errado.** `load_config()` copia `config.example.json` — que é o arquivo **legado do BlueStacks** (`HD-Adb.exe`, instâncias `Pie64*`) — em vez dos `DEFAULTS` do LDPlayer (`src/config.py:96-100`). Num clone limpo, o ADB não é encontrado.
5. **Zero testes, zero CI, zero lint.** Não há como validar mudança sem abrir o emulador.

---

## 2. Visão geral do repositório

| Item | Valor |
|---|---|
| Linguagem | Python 3.10+ (testado 3.12) |
| Dependências | `opencv-python>=4.10`, `numpy>=2.0`, `pillow>=10.0`, `customtkinter>=5.2`, `pytesseract>=0.3.10` |
| Plataforma | **Windows apenas** (input Win32 + `ctypes.windll`) |
| Emulador | LDPlayer 9 via ADB (herança de nomes BlueStacks) |
| Linhas de Python | **15.638** (`src/` 13.978 · `scripts/` 1.641 · `main.py` 19) |
| Commits no branch | **1** (histórico sem granularidade) |
| Testes automatizados | **0** |
| CI / lint / type-check | **nenhum** |
| Licença | **nenhum arquivo** (só aviso de ToS no README) |

### 2.1 Arquitetura (4 camadas)

```
LDPlayer (ADB) ──screenshot RGB──▶ OpenCV / OCR ──▶ tasks ──▶ tap (ADB ou Win32)
                                      ▲                              │
                                      └────────── GUI (CustomTkinter) ─┘
                                                   │
                                          config.json + assets/pt/*.png
```

| Camada | Arquivos | Papel |
|---|---|---|
| `src/adb/` | `device.py`, `ldplayer.py`, `bluestacks.py`, `game.py`, `win_input.py` | ADB, descoberta de instâncias, clique Win32, checagem do jogo |
| `src/vision/` | `matcher.py`, `auto.py`, `locator.py`, `screen_state.py`, `train_ui.py`, `upgrade_ui.py`, `gather_ui.py`, `buildings.py`, `ocr_buttons.py`, `layout.py` | Template matching, heurísticas de cor/contorno, OCR |
| `src/tasks/` | `base.py` + 12 tasks | Um módulo de jogo por arquivo; `BaseTask.can_run/run` |
| `src/engine/` | `worker.py`, `modules.py`, `characters.py` | Loop por instância, prioridade cidade→mapa, troca de personagem |
| `src/gui/` | `app.py`, `manager.py`, `templates.py`, `characters.py`, `game_check.py`, `theme.py` | Wizard de 3 passos + abas de módulos |
| `src/planner/` | `city_hall.py` | **Código morto** — nunca importado |
| `scripts/` | 7 arquivos | Ferramentas de recorte/auditoria descartáveis (fluxo BlueStacks antigo) |

### 2.2 Maiores arquivos

| Arquivo | Linhas | Observação |
|---|---|---|
| `src/gui/app.py` | **2.650** | Monolito: wizard + 3 módulos + calibração + janelas de marcação |
| `src/vision/train_ui.py` | 1.228 | 46 funções de visão do treino |
| `src/tasks/base.py` | 1.149 | `TaskContext` é um "god object" (65 métodos) |
| `src/adb/win_input.py` | 960 | Win32 puro; quebra import fora do Windows |
| `src/tasks/gather.py` | 844 | Fluxo de coleta mais completo do repo |
| `src/vision/upgrade_ui.py` | 713 | Detecção de setas/botões por cor |
| `src/vision/gather_ui.py` | 635 | 19 funções |
| `src/tasks/train.py` | 603 | Módulo mais maduro |
| `src/engine/worker.py` | 458 | Loop, idle, captcha, troca de personagem |

---

## 3. Estado real, módulo a módulo

Legenda: ✅ funciona · ⚠️ parcial · ❌ não funciona hoje

| # | Módulo | Task | Status | Evidência / dependência | O que falta |
|---|---|---|---|---|---|
| 1 | **Treino** | `TrainTask` | ✅ | Templates PT completos (`train_menu_*`, `train_confirm`, `train_speedup`, `train_tier_t1..t5`); aba própria; painel detectado por visão | Validação ao vivo; simplificar `train_ui.py` |
| 2 | **Coletas (mapa)** | `GatherTask` | ✅/⚠️ | Templates PT completos (`search_lupa`, `search_buscar`, `search_food/wood/stone/gold`, `search_plus/minus`, `gather`, `march`, `reunir`) | Testar ponta a ponta; reduzir 19 funções de visão |
| 3 | **Coleta na cidade** | `CityCollectTask` | ✅ | Só cor (bolhas de recurso), sem template | — |
| 4 | **Aliança** | `AllianceTask` | ✅ | `find_help_icons()` por cor | Template opcional para robustez |
| 5 | **Pop-ups** | `PopupTask` | ⚠️ | Funciona por `CLOSE_POINTS` (layout) e `_looks_like_overlay` (cor) | Template `close` (ausente); `claim`/`confirm` ausentes |
| 6 | **Upgrade / Prefeitura** | `UpgradeTask` | ⚠️ | Visão por seta verde + cadeia de "Ir" | **Sem UI de marcação**; `upgrade.png` ausente; GUI força `False` |
| 7 | **Pesquisa** | `ResearchTask` | ❌ | `can_run()` exige template `research` → **sempre `False`** | Template + calibração da Academia |
| 8 | **Hospital** | `HealTask` | ⚠️ | Só `find_heal_icons()` por cor | `heal.png`, `hospital_wounded.png` |
| 9 | **Missões** | `QuestsTask` | ⚠️ | Só badge vermelho lateral | `quest`, `chapter_quest`, `daily_quest` |
| 10 | **VIP / Taverna** | `VipTavernTask` | ⚠️ | Só heurística de cor perto do VIP | `vip_chest`, `tavern_chest`, `tavern_open` |
| 11 | **Escoteiros** | `ScoutTask` | ❌ | Guarda explícita: sem `scout`/`explore` → retorna `False` | Templates + calibração do Scout Camp |
| 12 | **Bárbaros** | `BarbariansTask` | ⚠️ | Cliques por proporção fixa (`0.78/0.55`, `0.62/0.55`…) | `search_barbarian.png`; GUI força `False` |
| 13 | **Captcha** | `CaptchaWatchTask` | ❌ | `find_any(["captcha","verify","verification"])` → nenhum existe | **Templates de verificação** (risco de ban) |
| 14 | **Troca de personagem** | `SwitchCharacterTask` | ✅/⚠️ | Implementada, sem testes | Validação multi-conta |
| 15 | **Multi-instância** | `InstanceWorker` | ✅/⚠️ | Thread por instância, idle, reconexão | Testes; tratamento de resolução diferente |

### 3.1 Inventário de templates

**Presentes em `src/assets/pt/` (24):** `city_button`, `map_button`, `gather`, `march`, `reunir`, `search_lupa`, `search_buscar`, `search_food`, `search_wood`, `search_stone`, `search_gold`, `search_plus`, `search_minus`, `train_confirm`, `train_speedup`, `train_menu_barracks/archery/stable/siege`, `train_tier_t1..t5`.

**Críticos ausentes (8/11):** `close`, `confirm`, `claim`, `upgrade`, `search`, `alliance_help`, `quest`, `heal`.
**Outros referenciados e ausentes:** `captcha`, `verify`, `verification`, `research`, `scout`, `explore`, `village`, `cave`, `heal`, `hospital_wounded`, `quest`, `chapter_quest`, `daily_quest`, `vip_chest`, `tavern_chest`, `tavern_open`, `search_barbarian`.
**`src/assets/en/`:** apenas `README.txt` — **nenhum PNG**. O suporte a inglês anunciado no README não existe.

---

## 4. O que precisa ser feito — P0 (bloqueadores)

### P0-1 · A GUI desliga `upgrade`, `research` e `barbarians` automaticamente
**Arquivo:** `src/gui/app.py:1399-1410`

```python
def _persist_module_flags(self) -> None:
    tasks = self.config_data.setdefault("tasks", {})
    tasks["upgrade"] = False       # ← sempre False
    tasks["research"] = False      # ← sempre False
    tasks["barbarians"] = False    # ← sempre False
```

**Impacto:** qualquer interação com a GUI (mudar módulo, salvar CH, sincronizar) sobrescreve o `config.json` do usuário. Três módulos nunca podem ficar ligados.
**Correção:** ler o estado real de checkboxes/`config` e só escrever o que o usuário alterou; nunca forçar `False` em `_sync_config`.

### P0-2 · Não há interface para marcar prédios (Construções)
**Arquivos:** `src/gui/app.py:974` (`_build_buildings_module`, nunca chamado), `app.py:433-440` (só 3 abas), `app.py:368` (`module_upgrade` criado e nunca renderizado).

**Impacto:** `building_points` só pode ser preenchido editando JSON na mão. Sem ele, `UpgradeTask` aborta com *"Prefeitura não marcada"*, e Pesquisa/VIP/Escoteiros não têm prédio para clicar.
**Correção:** reexibir a aba **Construções** com o módulo pronto (`_build_buildings_module` já existe) e ligar `module_upgrade` ao checkbox; ou criar um assistente de calibração (captura → clique → salvar ponto), que já existe para treino (`MarkTrainTiersWindow`).

### P0-3 · Templates críticos ausentes
**Arquivos:** `src/assets/pt/`, `src/assets/en/`, lista em `src/engine/worker.py:243-255`.

**Impacto por template:**

| Template | Consequência |
|---|---|
| `captcha`/`verify`/`verification` | **Captcha nunca detectado** → o bot continua clicando em cima de uma verificação (risco real de ban). A promessa do README ("a instância pausa") não se cumpre. |
| `research` | Pesquisa nunca roda. |
| `scout`/`explore` | Escoteiros nunca rodam. |
| `heal`/`hospital_wounded` | Hospital só por cor (frágil). |
| `quest`/`chapter_quest`/`daily_quest` | Missões só por badge vermelho. |
| `vip_chest`/`tavern_*` | VIP/Taverna só por cor. |
| `close`/`confirm`/`claim` | Pop-ups e confirmações dependem só de layout/cor. |
| `search` | HUD do mapa sem template (há fallback por cor). |
| `alliance_help` | Ajuda de aliança só por cor. |

**Correção:** capturar os templates pela própria GUI (já existe *"Capturar template"*) e versionar em `src/assets/pt/`; preencher `src/assets/en/` ou remover a promessa de inglês do README.

### P0-4 · `config.json` nasce apontando para o BlueStacks
**Arquivo:** `src/config.py:96-100`

```python
if not target.exists():
    if CONFIG_EXAMPLE.exists():
        shutil.copy(CONFIG_EXAMPLE, target)   # ← copia o exemplo LEGADO
```

`config.example.json` contém `adb_path = C:\Program Files\BlueStacks_nxt\HD-Adb.exe` e instâncias `Pie64`, `Pie64_1`, `Pie64_2` — nada a ver com o LDPlayer.
**Impacto:** primeiro uso num clone limpo → *"ADB não encontrado"*.
**Correção:** sempre criar a partir de `DEFAULTS` (que já tem `C:\LDPlayer\LDPlayer9\adb.exe`) e transformar `config.example.json` em exemplo documentado do LDPlayer.

### P0-5 · CLI ainda é BlueStacks-only
**Arquivo:** `src/cli.py:24` — `parse_bluestacks_conf(config["bluestacks_conf"])`.

Com o `emulator: ldplayer` padrão, `bluestacks_conf` aponta para um arquivo inexistente → `--list` e `--screenshot` não retornam nada.
**Correção:** usar `parse_emulator_instances()` / `probe_all_instances()` (já existem em `src/adb/ldplayer.py`) conforme `config["emulator"]`.

### P0-6 · Inconsistência de zoom entre módulo e task
**Arquivos:** `src/tasks/upgrade.py:22` (`use_city_zoom = True`) + `:33` (`prepare_city_view(zoom=False)`); `src/tasks/research.py:12` + `:21` (mesmo padrão).

O worker aplica zoom (`_ensure_view_for_task`) e, logo em seguida, a task força o zoom inverso. Resultado: ciclo perdido, "flapping" de câmera e pontos de clique potencialmente desalinhados.
**Correção:** escolher um comportamento por módulo e remover o `use_city_zoom` redundante (ver P2-3).

### P0-7 · `win_input.py` quebra import fora do Windows
**Arquivo:** `src/adb/win_input.py:14-15` — `user32 = ctypes.windll.user32` no **topo do módulo**.

O core importa `win_input` só dentro de funções (ok), mas `scripts/deep_analysis.py:12` e `scripts/full_audit.py:12` importam no topo → esses scripts não rodam em CI/Linux.
**Correção:** mover `windll` para lazy init (`_get_user32()`), permitindo rodar a suíte de testes em qualquer SO.

### P0-8 · Sem testes, sem CI, sem lint
**Evidência:** nenhuma pasta `tests/`; `scripts/test_vision_auto.py` exige device real; nenhum `.github/workflows`, `pyproject.toml`, `ruff.toml`, `mypy.ini`.

**Testes viáveis sem emulador:** `TemplateMatcher` (template sintético em print sintético), `classify_screen`, matemática de nível do `gather_ui`, `_deep_merge`/`load_config`, `next_character`/`apply_character`, tabela do planner.

---

## 5. O que falta implementar — P1 (funcionalidades)

| # | Item | Detalhe |
|---|---|---|
| P1-1 | **Aba/fluxo de Bárbaros real** | Hoje são taps em coordenadas proporcionais fixas (`barbarians.py:52-70`). Precisa de template `search_barbarian`, leitura do nível por OCR e confirmação de marcha. |
| P1-2 | **Módulo "Paz"** | Anunciado no README; **não existe nenhum código** para ele. Ou implementar (escudo/paz, verificacao de timer) ou remover do README. |
| P1-3 | **Pesquisa funcional** | Template `research` + calibração da Academia + leitura de fila. O `ResearchTask` atual chuta 4 posições de "tech slot" — frágil. |
| P1-4 | **Hospital / Missões / VIP** | Capturar os 8 templates listados no P0-3 e adicionar calibração GUI para cada prédio. |
| P1-5 | **Escoteiros** | Templates `scout`/`explore` + marcação do Scout Camp. |
| P1-6 | **Planner de City Hall** | `src/data/city_hall.json` + `src/planner/city_hall.py` (95 linhas) estão **órfãos**: nenhum arquivo importa `planner`. Decidir: integrar ao `UpgradeTask` (sugerir próximo prédio) ou apagar. |
| P1-7 | **Idioma da interface** | `ui_language` existe em `config.py:12` mas **nunca é lido**; todas as strings da GUI são PT-BR hardcoded. Implementar dicionário de strings ou remover a chave. |
| P1-8 | **Suporte a inglês do jogo** | `src/assets/en/` vazio → `game_language: "en"` não funciona. Capturar templates EN ou documentar como não suportado. |
| P1-9 | **Validação de resolução** | Worker só **avisa** quando o screenshot ≠ 1280×720 (`worker.py:~228`). Deveria bloquear o início ou recalcular pontos. |
| P1-10 | **Modo dry-run / diagnóstico** | Capturar screenshot + salvar `captures/` quando uma task falhar; hoje o log é texto puro. |
| P1-11 | **Estatísticas por módulo** | Contador de ações/hora, tempo ocioso, filas enviadas — útil para farms. |
| P1-12 | **Agendador** | Janelas de operação (ex.: não rodar de madrugada), pausa por horário. |

---

## 6. O que podemos melhorar — P2 (qualidade)

### 6.1 Arquitetura e organização

| Problema | Evidência | Melhoria |
|---|---|---|
| **GUI monolítica** | `app.py` com 2.650 linhas e ~60 métodos | Separar em `views/wizard.py`, `views/train.py`, `views/gather.py`, `views/buildings.py`, `views/calibration.py` + um `BotController` |
| **`TaskContext` god object** | `base.py` 1.149 linhas, 65 métodos | Dividir em `Navigator` (ir/voltar/zoom), `UIClicker` (templates/OCR), `GameReader` (estado da tela) |
| **Atributos dinâmicos** | `ctx.city_view_ready`, `ctx.stop_event` com `# type: ignore[attr-defined]` (`worker.py:118-119`, `336-337`) | Declarar os campos no `@dataclass` |
| **Nomes BlueStacks remanescentes** | `BlueStacksInstance` é alias de `EmulatorInstance`; `src/adb/bluestacks.py` é um shim de reexport; `src/adb/__init__.py` exporta nomes antigos | Renomear para `EmulatorInstance`/`emulators/ldplayer.py`, manter alias por 1 versão |
| **Código morto** | `_build_placeholder_module` (`app.py:711`) sem chamadas; `_build_buildings_module` sem chamadas; `module_upgrade` sem widget; `planner/` órfão | Remover ou religar |
| **Scripts descartáveis** | `scripts/` 1.641 linhas, fluxo BlueStacks antigo, importam `win_input` no topo | Mover para `tools/` com README ou apagar |

### 6.2 Lógica e correção

| Problema | Evidência | Melhoria |
|---|---|---|
| **Ramo duplicado** | `_task_wants_zoom()` tem dois ramos idênticos (`worker.py:~95-100`); `use_city_zoom` das tasks nunca é consultado de fato | Simplificar para `module_use_zoom(config, task.name)` |
| **Default inconsistente** | `auto_locate_buildings` é `False` em `DEFAULTS` (`config.py:68`) mas o código lê `True` (`base.py:285`) | Unificar |
| **`swipe` que vira tap** | `device.swipe()` captura `AdbError` e faz `self.tap(x2, y2)` (`device.py:~168`) — clique indevido em caso de falha | Propagar o erro ou tentar `input swipe` de novo |
| **Zoom em dois lugares** | Worker aplica zoom e tasks forçam zoom inverso (P0-6) | Centralizar a política de zoom no worker |
| **`can_run` caro** | Cada task recebe screenshot novo (`99` chamadas a `shot(refresh=True)` no repo) | 1 screenshot por ciclo; atualizar só após ação |
| **Sem retry/backoff** | `_run()` do ADB falha na primeira exceção | Retry exponencial curto para `screencap`/`input` |

### 6.3 Performance

| Problema | Evidência | Melhoria |
|---|---|---|
| **Match em tela cheia por template** | `matcher.find()` converte RGB→BGR e roda `cv2.matchTemplate` no frame inteiro **a cada chamada** (`matcher.py:78`) | Cache do frame BGR por screenshot; ROI por zona (HUD, painel, mapa); pirâmide (downscale 0.5×) para templates grandes |
| **Muitos screencaps por ciclo** | 13 tasks × refresh + sub-refreshs | Reuso de frame + `shot(refresh=False)` quando não houve ação |
| **OCR sem cache** | `pytesseract` é chamado repetidamente no mesmo frame | Memoizar por hash do ROI |

### 6.4 Robustez e observabilidade

| Problema | Evidência | Melhoria |
|---|---|---|
| **Exceções engolidas** | ~65 `except Exception`, ~27 seguidos de `pass` (20+ só em `app.py`) | Logar ao menos `exc` em nível debug; falhas silenciosas escondem bugs de visão |
| **Logging improvisado** | Mistura de `ctx.log`, `print`, console da GUI e `logs/console.log` | `logging` com logger por instância, níveis, `RotatingFileHandler` e evento estruturado (task, ação, score) |
| **Sem estado persistente de erro** | Falha de visão não gera artefato | Salvar `captures/fail_<task>_<timestamp>.png` + score do match |
| **Sem validação de config** | Nenhuma checagem de tipos/faixas (delay negativo, threshold > 1) | Schema simples + mensagens claras na GUI |
| **Migração de config** | `config.example.json` legado ainda é seed | Versionar `config_version` e migrar |

### 6.5 Engenharia e empacotamento

| Item | Situação | Ação |
|---|---|---|
| `pyproject.toml` | não existe | Criar com metadados, `dependencies`, `[tool.ruff]`, `[tool.mypy]`, `[tool.pytest.ini_options]` |
| Pin de dependências | só `>=` | Fixar faixas testadas (`opencv-python>=4.10,<5`, `numpy>=2.0,<3`) |
| Tesseract | no `requirements.txt`, mas README diz "opcional" | Tornar extra opcional (`pip install .[ocr]`) |
| CI | inexistente | GitHub Actions: `ruff check`, `mypy`, `pytest` (unit only) |
| Empacotamento | só `.bat` | `PyInstaller` → `.exe` (já que é Windows-only) |
| Documentação | README desatualizado | Atualizar abas (são 3, não 4), remover "Paz", corrigir fluxo de marcação, adicionar seção de solução de problemas |
| Licença | ausente | Adicionar `LICENSE` (MIT/Apache) — hoje só há aviso de ToS |

---

## 7. Dívida técnica arquivo a arquivo

| Arquivo | Linhas | Problemas principais |
|---|---|---|
| `src/gui/app.py` | 2.650 | Monolito; 20+ `except/pass`; módulo de construções morto; `_persist_module_flags` força `False`; `module_upgrade` órfão; strings PT fixas |
| `src/tasks/base.py` | 1.149 | God object; 65 métodos; atributos dinâmicos; `raise NotImplementedError` no fim; sem tipagem de retorno em vários helpers |
| `src/vision/train_ui.py` | 1.228 | 46 funções; muitos limiares mágicos; sem testes |
| `src/adb/win_input.py` | 960 | `ctypes.windll` no import; docstrings citam BlueStacks; cache global de viewport sem invalidação clara |
| `src/tasks/gather.py` | 844 | Fluxo maduro, mas com muitos `continue` e logs; difícil testar |
| `src/vision/upgrade_ui.py` | 713 | Detecção por cor sensível a tema/idioma |
| `src/vision/gather_ui.py` | 635 | 19 funções, algumas duplicam `auto.py` |
| `src/tasks/train.py` | 603 | Bom, mas depende de `building_points` ou templates |
| `src/engine/worker.py` | 458 | `_task_wants_zoom` duplicado; `for msg in ensure_display_matches_adb(...): pass` descarta mensagens; inventário de templates hardcoded |
| `src/tasks/upgrade.py` | 303 | Zoom inconsistente; exige `city_hall` marcado |
| `src/tasks/research.py` | 56 | `can_run` impossível sem template; chuta posições de tech slot |
| `src/tasks/heal.py` | 59 | Só cor |
| `src/tasks/quests.py` | 86 | Só badge vermelho; lógica de blob duplicada de `auto.py` |
| `src/tasks/vip_tavern.py` | 49 | Só cor |
| `src/tasks/scout.py` | 48 | Inoperante sem template |
| `src/tasks/barbarians.py` | 82 | Coordenadas fixas |
| `src/tasks/alliance.py` | 40 | OK |
| `src/tasks/city_collect.py` | 56 | OK |
| `src/tasks/popups.py` | 74 | OK, mas depende de `close` ausente para o caminho template |
| `src/tasks/switch_character.py` | 111 | Sem testes |
| `src/adb/ldplayer.py` | 348 | Nomes legados; parsing de `vms/config` frágil |
| `src/adb/bluestacks.py` | 40 | Shim puro — remover após migração |
| `src/adb/device.py` | 203 | `swipe` vira tap; sem retry |
| `src/adb/game.py` | 150 | OK |
| `src/config.py` | 130 | Seed errado (P0-4); default inconsistente |
| `src/cli.py` | 104 | BlueStacks-only (P0-5) |
| `src/planner/city_hall.py` | 95 | **Órfão** |
| `src/data/city_hall.json` | — | **Órfão** |
| `scripts/*.py` | 1.641 | Descartáveis; quebram fora do Windows |

---

## 8. Plano de ação sugerido

### Sprint 1 — destravar o uso (1–2 dias)
1. Corrigir `_persist_module_flags` (P0-1).
2. Reexibir a aba **Construções** e ligar o checkbox de upgrade (P0-2).
3. `load_config` a partir de `DEFAULTS`; reescrever `config.example.json` para LDPlayer (P0-4).
4. Migrar `src/cli.py` para LDPlayer (P0-5).
5. Uniformizar a política de zoom (P0-6).
6. Capturar `captcha`, `verify`, `verification`, `close`, `confirm`, `claim` (P0-3) e testar a pausa por verificação.

### Sprint 2 — fundação de qualidade (2–3 dias)
1. `pyproject.toml` + ruff + mypy + pytest.
2. GitHub Actions (lint + testes unitários).
3. Lazy init de `windll` (P0-7).
4. Testes unitários: matcher, `screen_state`, config merge, personagens, planner.
5. Logger estruturado com rotação; remover `except/pass` silenciosos.

### Sprint 3 — completar módulos (1 semana)
1. Templates de `research`, `heal`, `quest`, `vip_chest`, `scout`.
2. Calibração GUI para Academia, Hospital, Taverna, Scout Camp.
3. Bárbaros com template + OCR de nível.
4. Decidir destino do planner (integrar ou remover).
5. Preencher `assets/en/` ou remover do README.

### Sprint 4 — refactor e performance (1 semana)
1. Quebrar `app.py` em views + controller.
2. Dividir `TaskContext` em Navigator/UIClicker/GameReader.
3. Renomear BlueStacks → Emulator.
4. Cache de frame BGR + ROI + reuso de screenshot por ciclo.
5. Extrair ~950 literais de layout para uma tabela de calibração por resolução.

### Backlog
Modo dry-run, dashboard de estatísticas, agendador, `.exe` via PyInstaller, i18n da GUI, migração de config versionada.

---

## 9. Riscos

| Risco | Severidade | Mitigação |
|---|---|---|
| **Ban por automação** (ToS da Lilith) | Alta | Já avisado no README; manter delays aleatórios e pausa por captcha (**hoje quebrada — P0-3**) |
| **Captcha não detectado** | Alta | Capturar templates de verificação + fallback por OCR |
| **Resolução diferente de 1280×720** | Média | Validar no início do worker e recusar/realinhar |
| **Foco de janela/DPI no Win32** | Média | `ensure_dpi_awareness()` já existe; adicionar teste de viewport |
| **Mudança de UI do jogo** | Alta | Templates + heurísticas de cor; prever suíte de "snapshot tests" com prints reais |
| **Histórico de 1 commit** | Baixa | Commits atômicos daqui em diante |
| **Sem licença** | Média | Adicionar `LICENSE` |

---

## 10. Números coletados

| Métrica | Valor |
|---|---|
| Linhas de Python | 15.638 |
| Arquivos `.py` | 47 |
| Maior arquivo | `src/gui/app.py` — 2.650 linhas |
| `except Exception` | ~65 |
| `except ... pass` silencioso | ~27 |
| Chamadas `shot(refresh=True)` | 99 |
| Literais de proporção `0.xx` | ~950 |
| Testes automatizados | 0 |
| Workflows de CI | 0 |
| Templates PT presentes | 24 |
| Templates PT críticos ausentes | 8 de 11 |
| Templates EN presentes | 0 |
| Commits no branch | 1 |
