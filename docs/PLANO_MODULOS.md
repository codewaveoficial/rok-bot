# Plano dos módulos e da sequência dentro da instância

Atualizado em **28/12/2026** (rodada 9). Este documento é o mapa de trabalho dos
módulos do RoK Bot: o que cada um faz hoje, o que falta, como será feito (MVP)
e **onde ele entra na sequência da instância**. O [README](../README.md) tem o
passo a passo de uso; aqui é o plano técnico.

> **Regra de ouro:** só ligue em produção um módulo marcado **✅ Pronto** ou um
> módulo **parcial** depois de validar o MVP ao vivo e guardar o log em
> `captures/`. Os parciais ainda têm fallbacks genéricos (botão azul/OCR) que
> podem clicar em “Comprar”, “Acelerar” ou “Ir”. **Nunca queremos gastar gemas.**

---

## 1. Resumo executivo

| # | Módulo | Fase | Estado hoje | Posição na instância | Próximo passo (MVP) | Esforço |
|---|--------|------|-------------|----------------------|---------------------|---------|
| 1 | Verificação/captcha | segurança | ⚠️ Só detecção; guarda antes de cada tarefa e no `tap_xy` (feito); 2 leituras negativas (feito); salva frame ao detectar; falta template real | 1º (sempre) | Capturar o template real (o frame é salvo em `logs/verificacao_*.png`); checar dentro de loops de toque | Médio |
| 2 | Pop-ups | segurança | ⚠️ Fecha os casos atuais; guarda de login, retorno honesto e limpeza antes do mapa (feito); fixture real da Forja; sem `confirm`/`claim` | 2º (sempre) | `confirm`/`claim`, fixtures de missão/Tropas (hoje protegidos como treino), limpeza no meio da cidade | Médio |
| 3 | Aliança (ajuda) | cidade | ✅ Pronto (validado no caso real) | 3º | Endurecer HUD, check de prontidão (feito), fixture do toast | Baixo |
| 4 | Coleta cidade | cidade | ✅ Pronto (validado no caso real) | 4º | Fixtures de outra era, negativos, overlay/abort | Baixo–médio |
| 5 | Hospital | cidade | ⚠️ Parcial (heurística + fallback azul; sem assets/testes) | 5º | Ponto do Hospital + `hospital_wounded`/`heal`/`confirm` + OCR restrito | Médio |
| 6 | Missões | cidade | ⚠️ Parcial (badge; fallback azul; sem assets/testes) | 6º | `quest`/`claim` + OCR de “Receber”; negar “Ir” | Médio |
| 7 | VIP / Taverna | cidade | ⚠️ Parcial (VIP não abre sem template; taverna com zoom divergente) | 7º | `vip_chest`/`tavern_*`/`claim`, alinhar zoom, confirmar recompensa | Médio |
| 8 | Treino | cidade (zoom) | ✅ Pronto (leidian0; leidian1 sem marcas); **zoom da cidade ligado por padrão** (29/12) | 8º | Recalibrar campos + lugar vazio na nova conta; validar 1 ciclo ao vivo com zoom | Baixo |
| 9 | Construções | cidade (zoom) | ⚠️ Parcial — **MVP validado ao vivo**: cadeia real recursiva, nega gemas/speedups, para em obra/fila; bot iniciou **Quartel 10→11** (timer 11:10:33); confirmação do timer corrigida/testada no frame real; falta um ciclo completo de sucesso pós-correção | 9º | Rodar um ciclo de sucesso após a correção; capturar “Comprar/Insuficiente/fila cheia” | Médio |
| 10 | Pesquisa | cidade (zoom) | ❌ Incompleto (gate bloqueia; cliques cegos) | 10º | Corrigir `can_run`, `research`, OCR de tecnologia/fila, negar gemas | Alto |
| 11 | Escoteiros | mapa | ❌ Incompleto (inerte sem template; sem confirmação) | 11º | Marcar campo + `explore`, confirmar envio, alinhar gates | Alto |
| 12 | Bárbaros | mapa | ⚠️ Parcial (cliques por posição; sem confirmação/cooldown) | 12º | `search_barbarian`, confirmar marcha, cooldown/orçamento, GUI `min_level` | Médio |
| 13 | Coleta no mapa | mapa | ✅ Pronto (validado 3/3; travas de sem tropas/recurso bloqueado em 29/12) | 13º (último) | Validar interação com marchas de escoteiro/bárbaro na lista Tropas; rodar o worker completo após as travas | Baixo |

**Conclusão:** os módulos que já podem rodar na sequência hoje são **Captcha
(detecção), Pop-ups, Aliança, Coleta cidade, Treino (leidian0), Coletas e o MVP
de Construções** (Prefeitura + pré-requisitos do planner, sem gemas/speedups,
parando em obra/fila). Pesquisa, Hospital, Missões, VIP/Taverna, Escoteiros e
Bárbaros precisam do MVP + validação ao vivo antes de ficar ligados.

**Transversal entregue (29/12):** a **troca automática pelos personagens
ESTRELA** (seção 3.14) já roda antes do ciclo: lê a lista no jogo, percorre as
estrelas, confirma cada troca pelo ✓ verde, volta à primeira e encerra a
instância. Foi validada no worker real com as 2 estrelas da leidian0.

---

## 2. Sequência correta do ciclo

Fonte única de verdade: [`src/engine/sequence.py`](../src/engine/sequence.py).

| # | Passo | Fase | Vista | Observação |
|---|-------|------|-------|------------|
| 1 | Verificação/captcha | segurança | qualquer | Só age se houver desafio; pausa para resolução manual |
| 2 | Pop-ups / limpar UI | segurança | qualquer | Fecha overlay/promo; não mexe em treino/upgrade/Tropas |
| 3 | Aliança (ajuda) | cidade | cidade normal | 1 toque ajuda todos; confirma por toast/sumiço |
| 4 | Coleta cidade | cidade | cidade normal | 1 toque por tipo de bolha |
| 5 | Hospital | cidade | cidade normal | Curar feridos (MVP pendente) |
| 6 | Missões | cidade | cidade normal | Resgatar recompensas (MVP pendente) |
| 7 | VIP / Taverna | cidade | cidade normal | Baú/taverna (MVP pendente) |
| 8 | Treino | cidade | **zoom** | Campo → vazio → campo; tier; TREINAR; acha os 4 campos em qualquer lugar |
| 9 | Construções | cidade | **zoom** | Rush da Prefeitura pela cadeia real de Ir; 1 ação por ciclo; para em obra/fila |
| 10 | Pesquisa | cidade | **zoom** | Academia (MVP pendente) |
| 11 | Escoteiros | mapa | mapa | Antes de bárbaros/coleta |
| 12 | Bárbaros | mapa | mapa | Antes da coleta, com orçamento de marchas |
| 13 | Coleta no mapa | mapa | mapa | **Sempre a última**; no sequencial finaliza a instância |

### Por que essa ordem

- **Segurança primeiro e antes de cada passo:** captcha/pop-ups são as únicas
  coisas que podem transformar qualquer clique em risco. O worker confere a
  verificação **antes de cada tarefa** (não só no começo do ciclo) e interrompe
  se o desafio aparecer no meio.
- **Ajuda → coleta cidade primeiro:** é a mais barata — ajuda é 1 toque e as
  bolhas somem se a cidade for mexida. O treino consome recursos e abre
  painéis, por isso vem depois, já no bloco com zoom (Treino → Construções →
  Pesquisa).
- **Dentro da cidade, os sem zoom primeiro:** Hospital, Missões e VIP/Taverna
  rodam na vista normal. Treino, Construções e Pesquisa usam zoom e ficam
  juntos no fim da cidade. Assim o worker não faz `mapa → cidade` só para
  tirar o zoom entre dois módulos. Antes a ordem era `heal → upgrade → research
  → quests → vip` e forçava uma ida ao mapa por ciclo.
- **Coleta é a última:** no modo sequencial, ao terminar a coleta o worker
  encerra, o bot fecha o emulador e vai para a próxima instância. Se todas as
  filas já estiverem ativas, a rodada também termina (sem reenviar).
- **Escoteiros e Bárbaros antes da coleta:** ambos usam marchas e podem
  aparecer na lista **Tropas**; a coleta lê essa lista e é fail-closed se houver
  linha não reconhecida. Por isso eles vêm antes, com orçamento/cooldown.

### Como conferir a sequência

- **GUI:** na aba **Central**, abaixo dos cartões, aparece **“Ordem ativa: …”**
  com os módulos ligados na ordem real. A aba **Hibernação** traz o card
  “Ordem do ciclo”.
- **CLI:** `python -m src.cli --plan` (ou `--plan Farm_2`) mostra a ordem ativa
  e os pré-requisitos de cada módulo **sem abrir o emulador**.
- **Log do worker:** `Ordem do ciclo: Verificação/captcha → Pop-ups → …`.
- **Testes:** `tests/test_sequence.py` e `tests/test_worker.py` travam ordem,
  fases, zoom e “gather por último”.

**Validação ao vivo (leidian1, 19:39 — [`captures/ordem_ciclo_leidian1_r9.log`](../captures/ordem_ciclo_leidian1_r9.log)):**
login → captcha → pop-ups → Aliança → Coleta cidade (10 → 0 bolhas) → Treino
(bloqueado com o motivo correto: “Campos de treino: Marque os 4 campos…”) →
Coleta no mapa (`3 coleta(s) ativa(s) — Comida 1, Madeira 1, Pedra 1` → não
reenviou) → `Rodada concluída (coleta já em andamento) — encerrando worker`.
**Observação:** no cold start logo após o login, a Aliança foi pulada enquanto o
jogo terminava de carregar (o pop-ups confundiu o loading com painel de
upgrade/Ir); a Coleta cidade esperou e rodou em seguida. A ordem e a
finalização funcionaram; fica como melhoria para a fase 6 uma espera de loading
mais forte antes do primeiro módulo de cidade.

---

## 3. Como cada módulo funciona hoje e como será feito

> **Assets:** ficam em `src/assets/pt/` e são lidos pelo `TemplateMatcher`; não
> existe chave `templates` no `config.json`. O que falta está no checklist da
> seção 4. Tesseract 5.5.6 está disponível nesta máquina, então OCR em PT
> funciona — mas não substitui template em botão que gasta recursos.

### 3.1 Verificação / captcha — 1º (sempre)

**Hoje.** `CaptchaWatchTask` detecta por templates `captcha/verify/verification`
(ausentes) ou OCR de palavras fortes (“verificação”, “captcha”, “sou humano”…) no
miolo da tela. Se detectar, **pausa a instância** e pede resolução manual; o
worker recheca a cada 5 s e só retoma após **duas leituras negativas**
consecutivas (uma falha isolada do OCR não volta a clicar). Não resolve o
desafio por design. O worker confere `is_verification` **antes de cada tarefa**
(não só no início do ciclo); o `clear_ui` também interrompe se houver
verificação. O `tap_xy` também chama a guarda (com intervalo de 2 s para não
rodar OCR a cada toque; configurável em `captcha_tap_guard_interval_s`): se o
desafio aparecer no meio de um loop (ex.: 12× “−”), o toque é bloqueado e a
task marca `captcha_detected`; o worker pausa mesmo que a tarefa capture a
exceção. Ao detectar (task, guarda ou worker), o frame é salvo em
`logs/verificacao_*.png` para extrair um template real.

**Riscos.** Sem templates, depende do OCR (falso negativo → segue clicando;
falso positivo → pausa segura). O cache do detector é por `id` do array. O
frame real de captcha ainda não foi observado ao vivo; o template real continua
pendente. O throttle de 2 s permite, no máximo, poucos toques antes de perceber
o desafio (muito melhor que antes, mas não zero).

**MVP / sequência interna.**
1. Capturar **um template real** de tela de captcha (maior ganho de segurança) e
   um fixture para teste. **Pendente:** nenhum captcha apareceu nas sessões ao
   vivo; quando aparecer, o frame estará em `logs/verificacao_*.png`.
2. ~~Exigir duas leituras negativas para retomar.~~ Feito e testado.
3. ~~Conferir verificação dentro de loops de toques.~~ Feito no `tap_xy` (com
   throttle); coberto por `tests/test_captcha_guard.py`.
4. ~~Testes: detecção por template/OCR, pausa e retomada; nunca clicar no
   desafio.~~ Feito (`test_captcha.py`, `test_captcha_guard.py`,
   `test_worker.py`).

**Posição.** 1º do ciclo. É a única “tarefa” que pode interromper qualquer
fase. **Não desligar.**

### 3.2 Pop-ups / limpar UI — 2º (sempre)

**Hoje.** `PopupTask.can_run` só age com overlay reconhecido (promo/loja,
convite de aliança, modal de recompensa) ou diálogo de saída. Protege painel de
treino, painel de upgrade/Ir e (via `clear_ui`) o painel Tropas. Promo/loja
fecha **somente com back** (até 5×); convite fecha pelo X próprio; o resto usa
X por forma/cor/template `close` e `confirm/claim` (ausentes) com OCR/
“botão azul”. `PopupTask` é forçado em `_enabled` (captcha/pop-ups).
O worker também roda pop-ups no início do ciclo. **Guarda de login** adicionada
no `can_run` e o task agora retorna **False** se o popup persistir (salva o
frame), para o worker não logar “ação feita” com overlay aberto.
O worker roda pop-ups **de novo antes da fase do mapa** (limpeza leve entre
fases). Validado ao vivo com o painel real **“ESPECIAIS DA FORJA”**: abriu,
detectou `promo` e fechou **somente com back**, sem tocar no X vermelho que o
detector achou perto das gemas (1147,30) — ver `captures/popup_forja_real.png`,
`tests/fixtures/popup_forja_l1.png` e `tests/test_popups.py`.

**Riscos.** `confirm/claim` ausentes → fallback azul genérico; heurística de
“promo” casa painel de busca em fixtures; **Missões e Tropas são classificados
como painel de treino** e o pop-ups não mexe neles (proteção); painel órfão
desses casos depende de `prepare_city_view`/`_close_unknown_overlay`; a limpeza
no meio da cidade ainda depende de cada tarefa chamar `clear_ui`.

**Endurecimento pós-teste ao vivo (29/12, 13h).** Numa execução real da leidian0
o `clear_ui` clicou no X claro do topo em **(1118,22)** e depois num X vermelho
da barra de eventos em **(1003,69)**; o primeiro abriu **“Reabastecer Recursos”**
e deixou a tela presa em carregamento, pulando todas as tarefas do ciclo. O
convite de aliança também usava um X estimado **(690,198)** quando não achava o
X real. Correções:
- `find_invite_close` **não devolve mais posição estimada**: sem X claro
  detectado, retorna `None`;
- `_overlay_reason` só considera `alliance_invite` se o X confiável existir
  (falso positivo dos dois botões azuis não bloqueia mais Aliança/Coleta/Treino);
- `PopupTask` não clica em convite sem X confiável; se o X não fechar, tenta
  `back` e desiste (sem caçar X no topo);
- `clear_ui` aplica `_close_point_allowed` ao **X vermelho** e ao **X por
  forma**, e exige `point_on_panel` para o fallback `CLOSE_POINTS`;
- testes: `test_clear_ui_safety.py`, `test_alliance_invite.py` (sem X não
  clica), além dos testes de guarda existentes.

**MVP.**
1. ~~Guarda de login no `can_run` e não retornar True quando o popup persistir.~~
   Feito e testado.
2. ~~Reexecutar uma limpeza leve entre fases (antes do mapa).~~ Feito no
   worker; validado no ciclo ao vivo (não havia popup antes do mapa).
3. Capturar `confirm` e `claim`; restringir `looks_like_promo_panel` para não
   casar login/busca.
4. ~~Fixture real de promo + testes de back sem tocar em X/gemas.~~ Feito
   (`popup_forja_l1.png`). Ainda faltam fixtures reais de login/busca/Tropas e
   um popup persistente real (o teste de persistência usa frame sintético).

**Posição.** 2º e também como guarda entre fases. Hoje a limpeza no meio do
ciclo depende de cada tarefa chamar `clear_ui`/`prepare_city_view`.

### 3.3 Aliança (ajuda) — 3º

**Hoje.** Reconhece o **aperto de mão** embutido
(`assets/pt/alliance_help_button.png`), toca no centro, espera 1 s e confirma
pelo toast OCR “Você ajudou todos os membros.” e/ou pelo desaparecimento do
botão; repete uma vez se o botão continuar; não declara sucesso sem confirmar.
Testes: 6 de visão (5 fixtures reais) + 8 de tarefa com contexto fake.

**Riscos.** A trava de HUD usa só “azul no canto inferior esquerdo” (pode ser
verdade no mapa); toast depende de Tesseract/captura em 1 s; se um painel
desconhecido cobrir o widget, o sumiço pode confirmar em falso; template único.

**MVP.** Endurecer HUD de cidade; capturar um frame real do toast; testar
negativos (mapa, painel, badge sem aperto, login); check de prontidão (feito).

**Posição.** 3º. Ajuda primeiro, antes de qualquer ação que abra painel.

### 3.4 Coleta cidade — 4º

**Hoje.** Reconhece as bolhas pelo **ícone dentro do cartão** (4 templates
embutidos `city_bubble_*`), funciona em cartão bege e branco, toca **uma vez
por tipo** (1 toque coleta todas as bolhas do mesmo recurso), em até 2
passadas/6 toques, redetecta e confirma pelo desaparecimento; guardas de
login/modal/HUD de cidade. Testes: 5 de visão (2 cidades reais, 2 logins,
blank) + 9 de tarefa.

**Riscos.** Outras eras/temas não testados (no painel Tropas foi preciso criar
variantes escuras — pode acontecer com as bolhas); sucesso inferido por
desaparecimento, não pelo total de recursos; limite de 6 toques; caminho de
overlay/abort sem teste; `can_run` devolve True fora da cidade (o worker
salva).

**MVP.** Capturar cidade de leidian1/outra era; negativos (mapa, busca,
Tropas); testes de overlay/abort; check de prontidão (feito).

**Posição.** 4º, antes do bloco com zoom. É a fonte mais barata de recursos e as
bolhas podem sumir quando a cidade é mexida.

### 3.5 Treino — 8º (grupo de zoom)

**Hoje.** Fluxo mais completo do bot. Exige ao menos 1 campo marcado em
`building_points` (`barracks`, `archery_range`, `stable`, `siege_workshop`).
Por campo: **campo → lugar vazio → campo**, confirma painel de treino, lê o
menu radial (`>>` = já treinando), seleciona o **tier** (calibrado/template/
Hough/layout), clica **TREINAR** (template/OCR/fallback) e tenta T1 se o tier
estiver bloqueado; sucesso = painel virou ACELERAR/sumiu; retry de TREINAR e
cooldown de 180 s. Todos os 11 assets de treino existem (menus, confirm,
speedup, tiers). `empty_click` fica em `ui_points`; tiers em `train_tiers`.

**Corrigido nesta rodada.** A prontidão/`module_requirements` usava chaves
erradas (`archery`, `stable`, `siege`) e procurava `empty_click` em
`building_points`; além disso aceitava “templates completos” como suficientes,
embora `TrainTask.can_run` exija campo marcado. Agora as três fontes usam as
chaves reais e **exigem ao menos 1 campo marcado**; os testes foram atualizados.
A leidian1 não tem `building_points`/`ui_points`: a prontidão mostra ✖ e o
startup desliga o treino.

**Zoom no Treino (29/12).** Antes o `TrainTask` forçava `prepare_city_view(zoom=False)`
e campos marcados em vistas diferentes podiam não ser achados. Agora:
- `modules.train.use_zoom` é **true por padrão** (checkbox “Usar zoom da cidade
  no treino” na aba Treino; configurável);
- `TrainTask._ensure_city_for_training` garante a cidade e aplica
  `prepare_city_view(zoom=module_use_zoom(...))`; o worker já entrava com a
  vista certa, e a task deixou de forçar sem zoom;
- a ordem do ciclo colocou o Treino no **grupo de zoom, antes de Construções**
  (a ordem prática com os módulos ativos hoje — Aliança → Coleta cidade →
  Treino → Construções → Coleta — não mudou);
- **marcação:** `Marcar campos de treino` já usava o zoom do módulo;
  `Marcar lugar vazio` agora também captura com o **mesmo zoom do Treino**
  (`ui_points.empty_click`), para o clique no vazio funcionar na vista afastada.
  Ao mudar o checkbox, é preciso **remarcar os 4 campos e o lugar vazio**. A
  captura de marcação parte de uma câmera renovada (**mapa → cidade**) e grava
  uma referência compacta dos 4 campos (`train_zoom_ref`) para conferir o zoom;
- **conferência e recuperação (29/12, ~17:45):** depois do Ctrl+wheel,
  `TaskContext._apply_city_zoom` compara recortes 16×12 dos 4 campos com a
  referência (`src/vision/city_zoom.py`): exige ao menos 2 de 4 alinhados.
  Se não alinhar, loga “Zoom NÃO confere…” e tenta **reencontrar os campos pela
  imagem** (`relocate_train_fields`): busca cada campo perto do ponto
  configurado (±140 px) e, se faltar algum, varre a área jogável da cidade.
  Exige todos os campos com pontuação ≥ 0,45 e em posições distintas. Achando,
  atualiza os pontos do **personagem ativo** (cópia efetiva + entrada em
  memória; não sobrescreve os do F1) e revalida;
- se a busca pela imagem não localizar todos, **abre o mapa, volta à cidade e
  reaplica** o zoom (até 3 tentativas), tentando localizar de novo. Persistindo,
  salva `logs/treino_campos_falhou_*.png`, retorna falha e **não treina com a
  vista errada**. Sem referência, renova a câmera pelo mapa antes de aplicar e
  avisa para remarcar. A referência é salva/renovada ao abrir “Marcar campos de
  treino” com zoom (os marcadores precisam estar certos);
- testes: `test_train_uses_city_zoom_by_default_and_honors_module_toggle`,
  ordem em `test_sequence.py`/`test_worker.py`, `tests/test_city_zoom.py`
  (referência, overlay de treino, zoom errado, reset/reaplicação, falha segura,
  localização no F2, busca na cidade inteira e rejeição de não-cidade) e o GUI
  smoke (35 checks) salva `modules.train.use_zoom` e atualiza o selo.

**Validação ao vivo (29/12, ~16:55):** o usuário recalibrou os campos na
**conta nova** (2 personagens jovens) e rodou o bot. O log mostra “Módulo Treino:
aplicando zoom da cidade...”, “Zoom da cidade aplicado.”, os **4 campos**
marcados e o treino **T1 iniciado nos quatro** (Quartel, Campo de arqueiros,
Estábulo e Oficina de cerco) — treino com zoom **validado ao vivo**.

**Falha intermitente do zoom (29/12, ~17:40):** num ciclo o log mostrou cliques
nos pontos marcados sem abrir o menu e fallbacks em offsets; o usuário viu a
cidade fora da altura calibrada. No ciclo seguinte (17:49, após reiniciar), o
zoom alinhou e os 4 campos foram treinados. A conferência + reset acima foi
implementada para detectar e corrigir esse caso; no teste das 18:24–18:44 a
conferência detectou 0/4 no F2, tentou o reset 3× e **não treinou com a vista
errada** (falha segura validada ao vivo).

**F2: campos em posições diferentes (29/12, ~18:40):** o teste do usuário
mostrou o F1 completando os 4 campos e a troca para o F2 sendo confirmada pelo
✓ às 18:40:46; no F2, porém, a conferência deu **0/4** em todas as 3 tentativas
e o treino foi pulado. Diagnóstico: o F2 tem os mesmos 4 campos, mas os pontos
herdados do F1 ficam deslocados (~10–25 px; padrão compatível com câmera ~7%
mais fechada/layout diferente). **Correção:** antes de desistir/resetar, o bot
procura cada campo pela imagem (recortes de referência como descritores),
primeiro perto do ponto herdado e depois na cidade inteira. Achando todos,
atualiza `building_points` do personagem ativo na sessão e revalida.
**Validação manual ao vivo no F2 (29/12 ~19:05):** reset + zoom aplicados; a
busca local achou **Quartel (699,143), Arqueiros (779,194), Estábulo (884,248)
e Cerco (958,305)** — conferência 4/4 (0,69–0,97) — e o toque em (699,143)
abriu o painel **Quartel Nível 2**. **Falta rodar o worker completo no F2 com
essa localização automática** (treino após a troca).

**Riscos.** `_click_treinar` pode cair em botão azul/layout quando a ação
lida é `ir/unknown` e declarar sucesso só pelo painel sumir; não valida
capacidade/fila de tropas; calibração só na leidian0.

**MVP.** Calibrar a leidian1 (4 campos + lugar vazio + tiers); fail-closed para
`ir/unknown`; fixtures de painel ocioso/treinando/tier bloqueado; testes de
tier/TREINAR; validar 1 ciclo ao vivo.

**Posição.** 8º, no grupo de zoom (antes de Construções); na prática, com os
módulos ativos atuais, continua depois de Aliança/Coleta cidade e antes de
Construções.

### 3.6 Hospital — 5º

**Hoje.** `can_run` aceita template `heal`/`hospital_wounded` (ausentes) ou
cruz vermelha por cor na região central. O run tenta template, depois clica no
primeiro ícone vermelho, tenta `heal/confirm` e, se houver overlay/confirm,
toca **às cegas em (0.70w, 0.78h)**; sucesso = contagem de ícones caiu. O ponto
`hospital` **não é usado** pelo task (só aparece na prontidão/aba Construções).
Sem teste do task.

**Riscos.** Cruz vermelha é sinal permanente → tenta todo ciclo mesmo sem
feridos; clique cego e `confirm` genérico podem tocar Curar/Acelerar/Comprar;
sem cooldown. `readiness`/`run_flags` agora cobrem o módulo (Hospital marcado
ou template; aviso “parcial”).

**MVP / sequência interna.**
1. Usar `building_points["hospital"]` para abrir o Hospital (marcação na aba
   Construções) e capturar `hospital_wounded` (badge na cidade), `heal` (botão
   Curar) e `confirm`.
2. OCR restrito a “Curar/Curar tudo”; **negar** “Instantâneo/Acelerar/Comprar/
   gemas”; remover o clique cego (0.70,0.78).
3. Confirmar pela mudança do painel/contagem antes/depois; fechar em falha.
4. Testes com fixture de cidade + painel; validar ao vivo na leidian0/1.

**Posição.** 5º, primeiro dos módulos sem zoom, antes do bloco com zoom.

### 3.7 Missões — 6º

**Hoje.** `can_run` por templates `quest/chapter_quest/daily_quest` (ausentes)
ou badge vermelho na lateral esquerda. O run abre por template/badge, em até 5
iterações tenta `claim/collect` e depois **qualquer botão azul** via
`find_confirm_button`; sucesso = contou cliques. Sem assets, sem teste.

**Riscos.** Fallback azul pode tocar “Ir” (navega para outro prédio) ou outro
botão; não há negação de gemas; badge vermelho pode ser de outro menu; não
confirma recompensa; não distingue diária/capítulo/evento.

**MVP.** Capturar `quest`, `daily_quest`, `chapter_quest` e `claim`; abrir pelo
template/badge; clicar **somente** em “Reivindicar/Receber/Coletar” reconhecido
por template/OCR; **nunca** “Ir”; remover o fallback azul cego; confirmar pelo
desaparecimento do item/recompensa; testes com badge sintético e painel.

**Posição.** 6º, antes do bloco com zoom.

### 3.8 VIP / Taverna — 7º

**Hoje.** `can_run` por templates `vip_chest/tavern_chest/tavern_open`
(ausentes) ou badge vermelho no canto superior esquerdo sob o avatar. O run
aplica `zoom=False`, tenta clicar `vip_chest` (só template; o badge detectado
não é usado como alvo) e depois `claim/collect/confirm`; se houver ponto
`tavern`, clica a Taverna e tenta `tavern_chest/tavern_open/claim/collect`.
Sem teste do task.

**Riscos.** Sem `vip_chest`, o caminho VIP nunca clica em nada; a Taverna é
marcada com o **zoom de Construções** (`upgrade.use_zoom=true`), mas roda com
`zoom=False` → coordenada marcada no zoom não vale no runtime; `claim`/`confirm`
genéricos; não confirma recompensa; badge pode disparar em login/loading.

**MVP.** Definir um caminho canônico de abertura: usar o **badge detectado**
como alvo de clique **ou** `vip_chest` visível na cidade; capturar
`vip_chest/tavern_chest/tavern_open/claim`; validar “Receber” por OCR/template e
**negar gemas**; alinhar o zoom da Taverna (marcar no mesmo zoom do runtime ou
mudar `vip_tavern.use_zoom`); guardar loading/overlay no `can_run`; confirmar
recompensa; testes.

**Posição.** 7º, antes do bloco com zoom.

### 3.9 Construções (upgrade) — 9º, com zoom

**Decisões do usuário (29/12):** MVP **só Prefeitura**, **sem gemas nem
speedups**, **parando em fila cheia/obra**. O usuário autorizou seguir a
**cadeia real de “Ir”** do jogo (pré-requisitos encadeados, nunca fillers) —
inclusive prédios fora da lista direta do planner. Na leidian1 a cadeia real
é: **Prefeitura 16→17 → “Ir” Hospital 15→16 → “Ir” Quartel 10→11**.

**Como ficou (implementado em `src/tasks/upgrade.py` + `src/vision/upgrade_flow.py`).**
- `can_run`: Prefeitura marcada, `city_hall` 1–25 com alvo em `rush_chain(ch)`
  e Tesseract disponível.
- Abre a Prefeitura pelo ponto marcado → **seta verde** do radial (maior blob
  verde; validado nos radiais reais) → lê o painel por OCR em ROIs reais:
  título (`Aprimorar … para o nível N`), botões ciano brilhantes na área
  inferior (OCR do blob ampliado: “Ir”, “Aprimorar”, “Comprar”…) e status.
- **Cadeia real:** no painel, se houver “Ir”, clica nele e segue
  recursivamente; valida cada prédio aberto pelo título e o nível-alvo pelo
  próprio painel; registra quando o prédio está fora da lista direta do
  planner (ex.: `barracks`/Quartel) e segue a cadeia real (autorizado). Nunca
  usa `next_upgrades` (que inclui fillers); detecta ciclo na cadeia e aborta.
- **Allow único:** só clica no botão cuja OCR é “Aprimorar/Atualizar/Construir”
  (uma vez por ciclo). O botão laranja “Instantâneo” fica fora do filtro de
  cor; “Ir” nunca é allow; “Comprar/Obter/Insuficiente” bloqueia; título não
  reconhecido/bloco “Acelerar”/“em andamento” bloqueia. Não há fallback de
  botão azul nem segundo clique.
- **Fila/obra:** se o pré-requisito está em obra, o radial mostra só Info +
  laranja de acelerar (sem seta verde) e o bot para. Status com “fila cheia/
  construtores ocupados” também para.
- **Sucesso:** exige **timer de obra (`hh:mm:ss`) por OCR perto do prédio
  clicado**; o timer é ancorado no **ícone verde de seta para cima** do prédio
  em obra e lido no recorte à direita (escala 2,5×, sem Otsu). O recorte amplo
  com Otsu fica como fallback (funcionou no Hospital; falhou no Quartel e foi
  corrigido). O painel fechando sozinho não basta. “Painel continua aberto” →
  falha, sem repetir o clique.
- **Câmera/zoom:** depois de qualquer navegação/obra o bot faz
  mapa→cidade para recentralizar (o “Ir” pana a câmera) e sinaliza
  `zoom_lost`; o worker reaplica o zoom no próximo módulo que precisa. O ponto
  da Prefeitura continua valendo no zoom calibrado.
- Cooldown padrão **300 s** (`DEFAULT_TASK_COOLDOWNS`/`config.example.json`);
  sem config `construction` nova; a aba Construções já tem “Nível da Prefeitura”
  (o planner usa esse valor) e a marcação da Prefeitura (no zoom do módulo).

**Validação.** Frames reais: `upgrade_panel_ir_l1.png` (Prefeitura 16→17 com
“Ir” e “Nível 16 Hospital”), `upgrade_panel_ready_hospital_l1.png` (Hospital
14→15 com “Aprimorar” + “Instantâneo 689”), radiais da Prefeitura/Hospital,
`upgrade_radial_inprogress_l1.png` (Hospital em obra, só Info + laranja),
`upgrade_after_start_hospital_l1.png` (timer real 05:32:50),
`upgrade_panel_hospital_16_ir_l1.png`, `upgrade_panel_barracks_11_ready_l1.png`
e `upgrade_after_start_barracks_l1.png` (timer real **11:10:33**). Testes:
`tests/test_upgrade_flow.py` cobre OCR/classificação, negações, fila, radiais,
os dois timers reais, a **cadeia completa** Prefeitura→Hospital→Quartel e a
recusa de prédio fora do plano.

**Ao vivo (leidian1, 29/12):**
- ~00:2x: o bot planejou CH16→17, abriu a Prefeitura, clicou “Ir” e **parou no
  Hospital em obra** sem clicar em laranja/Comprar (`captures/construcoes_parada_fila_r10.log`).
- ~10:5x: o Hospital 14→15 terminou; o bot seguiu Prefeitura→Hospital 15→16 e
  **parou no Quartel**, que não estava na lista direta do planner; a proteção
  funcionou. O usuário autorizou seguir a cadeia real do jogo.
- ~11:26: já com a cadeia recursiva, o bot fez Prefeitura→Hospital→**Quartel
  10→11**, clicou **“Aprimorar” uma vez** e a obra **iniciou** — timer
  **11:10:33** na tela e comida 457,1K → 405,9K, sem gemas/speedups. A
  verificação de sucesso daquela execução falhou porque o OCR do timer lia a
  ROI ampla; corrigida para ancorar no ícone verde, o frame real agora lê
  **11:10:33** (`test_timer_after_start_is_evidence`). O log da execução
  registra “sem ação” por causa desse bug de confirmação, já corrigido.

**Pendências / próximos passos.**
1. Rodar **um ciclo de sucesso completo** depois da correção do timer (o
   Quartel está em obra por ~11 h; ao terminar, o bot tenta o Hospital 15→16 —
   pode faltar recurso, e aí deve parar em “Comprar/Insuficiente”).
2. Capturar os estados reais de “Comprar/Obter/Insuficiente”, “fila cheia” e
   eventual diálogo de confirmação (o clique real abriu a obra direto, sem
   diálogo); o classificador já bloqueia essas strings.
3. Cuidado com o **zoom/câmera**: o recenter (mapa→cidade) + `zoom_lost` foi
   implementado e testado ao vivo; o ponto da Prefeitura continua calibrado
   para o zoom do módulo.
4. Quando o bot errar por nível salvo desatualizado, o painel/log avisa;
   ajustar “Nível da Prefeitura” na aba Construções.

**Posição.** 9º, depois de Treino e **antes de Pesquisa** (mesmo
zoom). Cobre 1 ação de obra por ciclo; não sobe prédios fora da cadeia da
Prefeitura.

### 3.10 Pesquisa — 10º, com zoom

**Hoje.** **Estruturalmente bloqueada:** `can_run` só retorna True se o
template `research` casar **no frame atual** (cidade), mas o botão PESQUISAR só
aparece depois de abrir a Academia; `research.png` não existe. O run, se
chegasse a rodar, abre a Academia, procura `research` ou clica (0.70,0.78),
percorre **4 slots fixos** de tecnologia, tenta `research/confirm` e considera
sucesso se o template sumiu, sem overlay e com diff de pixels > 8. Sem testes.

**Riscos.** Cliques cegos em slots/botão; “Acelerar/Concluir com gemas”; diff de
pixels fraco; fila/tecnologia não lida; se `research.use_zoom` divergir de
`upgrade.use_zoom`, a Academia marcada fica no zoom errado.

**Status:** ❌ Incompleto (corrigido no cartão/README nesta rodada). O painel
“Pronto para rodar” mostra aviso de módulo parcial/incompleto.

**MVP / sequência interna.**
1. Corrigir o gate: `can_run` = Academia marcada **e** template `research`
   existente (não “template visível na cidade”); abrir a Academia primeiro.
2. Capturar `research` (botão PESQUISAR dentro da Academia) e `confirm`.
3. Ler a tecnologia/fila por OCR/template; escolher uma tecnologia segura
   (prioridade em `city_hall.json` ou primeira disponível); **negar** gemas/
   instantâneo; confirmar pela fila/timer/estado antes de retornar True.
4. Remover os 4 slots cegos; testes com fixtures (cidade, painel idle, início,
   fila ocupada, gema); validar ao vivo.

**Posição.** 10º, depois de Construções, mesmo zoom. Não ligar até o MVP.

### 3.11 Escoteiros — 11º

**Hoje.** **Inerte:** `can_run` exige template `scout` ou `explore` (nenhum
existe); `tasks.scout=false`. O run, se houver `scout_camp` marcado, vai à
cidade e clica o campo; senão exige template e abre o mapa para clicar `scout`
(apenas `scout`); depois clica `explore/scout/village/cave`, espera 0,6 s, tenta
`confirm/march/explore` e faz `clear_ui`. Retorna True já pelo primeiro clique,
**sem confirmar o envio**. Sem teste do task.

**Corrigido nesta rodada.** `readiness` e `_instance_run_flags` aceitavam
`village/cave`, mas `can_run` só aceita `scout/explore` (prontidão dizia OK e a
task não rodava). Agora as três fontes exigem os mesmos templates; marcar o
campo sozinho não libera o módulo (o MVP vai alinhar isso).

**Riscos.** Módulo inerte; `village/cave` não abre o fluxo; sem seleção de
alvo/quantidade; `clear_ui` pode fechar antes de o envio registrar; escoteiros
consomem vagas de marcha e podem aparecer na lista Tropas (interação com a
coleta).

**MVP.** Marcar `scout_camp`; capturar `explore` (e confirmação); abrir o
campo → EXPLORAR → escolher alvo (se necessário) → confirmar → **verificar o
envio** (timer/fila/lista Tropas) → fechar em falha; alinhar `can_run`/
prontidão; testes com fixture e fake ctx; validação ao vivo obrigatória.

**Posição.** 11º, primeiro do mapa (antes de bárbaros e coleta).

### 3.12 Bárbaros — 12º

**Hoje.** `can_run` só recusa loading/modal (roda de qualquer tela). O run lê
`barbarians.min_level`, abre o mapa, clica a lupa, seleciona bárbaro por
`search_barbarian` (ausente) ou **clique cego em 0,78w × 0,55h**, ajusta o
nível com −/+ (12× “−” e depois “+”) por template/cor/layout, procura BUSCAR
e clica Atacar/Marchar por OCR/blob azul/template; retorna True após o clique,
**sem verificar a marcha**. Sem cooldown. Testes só do ajuste de nível em
painel sintético.

**Riscos.** Três referências conflitantes para o ícone de bárbaro
(`SEARCH_BARBARIAN_ICON`, `layout`, fallback 0.78/0.55) — o fallback
provavelmente erra o alvo; −/+ e BUSCAR foram calibrados no painel de Comida;
12 toques gastam ~7–16 s; sem confirmação; sem cooldown pode consumir vagas de
marcha e fazer a coleta falhar; `min_level`/`max_level` não estão na GUI (só
`min_level` no config é usado); prontidão sempre OK.

**MVP.** Capturar `search_barbarian` do painel real; substituir cliques cegos
pela constante/template corretos; validar seleção e **confirmar Atacar/Marchar
e o envio** (lista Tropas); cooldown/orçamento de marchas antes da coleta;
expor `min_level`/`max_level` na GUI (ou remover `max_level`); testes com
fixtures reais; validar com escoteiro/bárbaro ativo na lista Tropas.

**Posição.** 12º, imediatamente antes da coleta, com controle de marchas.

### 3.13 Coleta no mapa — 13º (último)

**Hoje.** Validada em 19:11 (3/3). Abre o mapa, lê a lista Tropas, identifica
coletas por recurso (barras verdes + miniaturas; “a caminho” pelo alvo), envia
só as filas que faltam, preenche vagas, confirma pela lista e volta à cidade.
Se houver linha não reconhecida, **não envia** e salva `gather_list_debug.png`.
Fecha o painel Tropas sempre que abre. A coleta sinaliza hibernação/encerramento.

**Travas pós-teste (29/12, 19:35–19:55).** No teste do usuário, a Fila 1
(Comida) saiu; a Fila 2 (Madeira) abriu o modal **“Novas tropas”** com
**“Nenhuma tropa para enviar em marcha”**, **“Nenhuma unidade selecionada”** e
**“Unidades: 0/11.000”**, mas o botão MARCHAR continuava laranja. O bot tentou
MARCHAR, repetiu, clicou num “X” falso em (655,205) e não conseguiu fechar o
modal. Além disso, na conta nova (Idade do Bronze) **Pedra e Ouro aparecem
cinzas** no Search; clicar em Pedra não troca a aba (o painel continua em
“Bárbaros”) e o bot ajustava nível/BUSCAR no painel errado.

Correções:
- `no_troops_to_send` (OCR em `gather_ui.py`): lê “Nenhuma tropa para enviar”,
  “Sem unidades” e “Unidades/Units: 0/…” antes de clicar em MARCHAR; se o
  primeiro clique passou, a checagem ocorre de novo antes de repetir o clique.
- `_cancel_march_ui`: tenta primeiro o **back do Android**; se o modal continuar
  aberto e o título **“Novas tropas”** for confirmado por OCR, clica no **X do
  cabeçalho** (detectado na faixa superior direita ampliada; fallback na
  coordenada do modal). O detector genérico de X/`clear_ui` fica por último.
  Nada de clicar na barra de eventos do topo.
- `resource_icon_locked`: antes de selecionar, mede saturação e pixels
  coloridos do ícone do recurso. Ícone cinza = bloqueado; não clica, salva
  debug, fecha a busca com back e pula a fila. Conta antiga com Pedra liberada
  continua aceita (ícone colorido).
- Se todas as filas forem puladas por `no_troops` ou `resource_blocked`, a task
  marca `skipped_reason` para o worker não tratar como falha de ciclo nem
  repetir a coleta à toa.

**Evidências/validação:** `tests/fixtures/gather_no_troops_l0.png` (frame real
do modal sem unidades), `gather_search_locked_l0.png` e
`gather_search_wood_l0.png` (Pedra/Ouro cinzas no F2; Comida/Madeira coloridas),
`gather_search_stone_unlocked_l1.png` (Pedra liberada na conta antiga) e
`gather_troops_available_l0.png` (modal real com 2.570/12.500 unidades, que não
pode ser confundido com “sem tropas”). No F2, o back fechou o modal “Novas
tropas” ao vivo; a detecção de “sem tropas” e os ícones bloqueados foram
validados nos frames reais. Testes: `tests/test_gather_guards.py` (10 testes).
**Falta rodar o worker completo depois dessas travas** (a coleta normal com
tropas disponíveis segue igual).

**Riscos / a validar.** Marchas de **bárbaro/escoteiro** ativas na mesma lista
podem virar linhas “unknown” ou barras genéricas e bloquear o envio; os
fixtures atuais só têm linhas de coleta. Validar com painel real contendo
marcha de bárbaro/escoteiro e, se necessário, filtrar apenas linhas “Coleta”.
Também vale conferir o comportamento depois que escoteiros/bárbaros passarem a
ser ligados.

**Posição.** 13º; é a última e finaliza a instância no modo sequencial.

---

### 3.14 Troca de personagens ESTRELA — transversal (antes do ciclo)

**Pedido do usuário (29/12):** clicar na foto do jogador → Configurações →
Personagem; o jogo lista os personagens. O bot deve **trocar de personagem e
passar por todos os que forem estrela**, repetindo o processo em todas as
contas da instância; depois de passar por todos, **voltar para o primeiro,
encerrar e ir para a próxima instância**.

**Fluxo real mapeado na leidian0 (4 personagens; 2 estrelas):**

```
cidade ou mapa → avatar (67,40)
→ PERFIL DO GOVERNADOR → engrenagem "Configurações" (1085,590)
→ CONFIGURAÇÕES → bloco "Personagens" (347,372)
→ PERSONAGENS: "PERSONAGENS ESTRELA" (2) / "PERSONAGENS NORMAIS" (2)
→ cartão com estrela dourada → "LOGIN DE PERSONAGEM"
→ "Entrar com este personagem?" → [NÃO vermelho] [SIM ciano]
→ carregamento / splash "Toque para Iniciar" → cidade
→ pop-up INFO (ex.: muralha) → CONFIRMAR → HUD da cidade.
```

O cartão ativo tem um **✓ verde** à esquerda. O avatar abre o Perfil tanto na
cidade quanto no mapa; a troca **não depende** de `is_in_city`.

**Implementação.**
- `src/vision/character_ui.py`: OCR/cor/forma dos títulos, cartões, estrela
  **dourada** (só ela é alvo; a estrela cinza dos normais nunca), ✓ verde,
  contagem do cabeçalho, rolagem/deduplicação por impressão digital do nome,
  pontos de clique (avatar, engrenagem, Personagens), diálogo de login (texto
  “Entrar com este personagem?” + blob ciano do SIM; o NÃO vermelho não é
  candidato) e botão textual **CONFIRMAR** do INFO. O bloco “Personagens” é
  procurado pelo rótulo em **toda a grade** de Configurações: a conta antiga o
  tinha na 2ª linha à esquerda e a conta nova (29/12) o mostra na 1ª linha à
  direita. Fixture real: `character_settings_new_l0.png`.
- `src/tasks/switch_character.py`: navegação pelo fluxo real; `discover_stars`
  lê todas as estrelas (rola até a contagem fechar) e volta à vista anterior;
  `switch_to` acha o cartão, clica, escolhe só SIM, espera splash/login/cidade,
  confirma INFO e **relê a lista exigindo ✓ verde no alvo**. Falhas não clicam
  em personagem normal nem declaram troca sem confirmação.
- `src/engine/characters.py`: `sync_star_characters` reaproveita a config de
  uma entrada existente com o mesmo nome (tolerante a OCR) ou cria uma em
  memória herdando CH/pontos/filas/treino da instância. Ordem = ordem da lista
  do jogo; entradas antigas ficam preservadas, mas fora da rotação.
- `src/engine/worker.py`: a rotação `switch_characters` é **uma camada antes do
  ciclo**. Descobre as estrelas uma vez por visita; **se o ativo já é estrela,
  começa por ele e só troca depois das tarefas** (se não é estrela, troca para a
  primeira antes do ciclo). A cada ciclo, só avança se **todas as tarefas foram
  avaliadas** e a tela final é cidade/mapa: tarefa bloqueada por vista/pop-up/
  carregamento/exceção, coleta que falhou sem ser “já coletando” ou tela final
  inválida marca o ciclo como **incompleto**; o worker repete no mesmo
  personagem (`character_cycle_max_retries`, padrão 3) e, se persistir, encerra
  a rodada **sem trocar**. Ao fim de um ciclo limpo, avança; na última estrela,
  volta para a **primeira da lista**, confirma e encerra. Cooldowns/caches por
  personagem são zerados, então o 2º personagem também tenta
  Treino/Construções no mesmo ciclo. Sem estrela/lista ilegível, cai para o
  ativo (não troca); se uma troca não for confirmada, **aborta a rodada** sem
  rodar tarefas no personagem incerto.
- `src/engine/sequential.py`: com a troca ligada, o limite da visita sobe para
  `sequential_visit_timeout_switch_s` (padrão **1800 s**), pois cada troca
  carrega o reino (~1 min) e relê a lista. Depois da volta ao primeiro, o worker
  encerra; o orquestrador fecha o emulador e abre a próxima instância.
- GUI: **Bot → Configuração → Personagens estrela** (checkbox por instância,
  liga/desliga `switch_characters`, texto explicativo e estado atual).

**Decisões de segurança.**
- Só cartões com **estrela dourada**; clicar no cartão de um normal é proibido.
- Diálogo de login: só o blob **ciano** (SIM); nunca o vermelho (NÃO).
- Sem confirmação do ✓ verde, não avança e não marca o alvo como ativo.
- Sem estrelas/contagem inconsistentes: não troca; processa só o ativo.
- **Ciclo incompleto não troca:** bloqueios de vista/pop-up/carregamento,
  exceções e coleta que falhou sem ser “já coletando” contam como pendência; o
  bot repete no mesmo personagem e, se não fechar, encerra sem trocar.
- Não usa `clear_ui` no fluxo de troca: num teste ao vivo ele clicou no
  topo-direito da HUD e abriu "Reabastecer Recursos" (o `city_button` também
  classificou a cidade como mapa). A troca passou a usar o avatar direto e
  alvos/backs pontuais.

**Validação ao vivo (leidian0, 29/12).**
- A lista real tem 4 cartões: 2 estrelas (`rksA001`, `RKS Murok 2`) e 2 normais
  (`Drogon BR`, `Governador2344405`). Descoberta leu **2 estrelas**,
  contagem 2, ativo `rksA001`; ao voltar para a lista com `RKS Murok 2` ativa,
  leu corretamente o ✓ no segundo cartão. A rolagem por 1 tela foi testada à
  parte com frames reais (mesma identidade/✓).
- Troca real `rksA001 → RKS Murok 2`: cartão 875,268 → diálogo → SIM 813,510 →
  splash → cidade do Murok (poder 757.885, VIP 6). O retorno
  `RKS Murok 2 → rksA001` também foi confirmado pelo ✓ verde. No teste de ida e
  volta, `switch_to` retornou **True** nas duas direções (281 s e 242 s) com as
  mensagens “ativo após a troca = RKS Murok 2 … confere” e “= rksA001 … confere”.
- **Worker completo (`--serve leidian0 --only popups,city_collect --once`):**
  descobriu 2 estrelas, rodou o ciclo em `rksA001`, trocou para `RKS Murok 2`
  (✓ conferido), rodou o ciclo (Coleta cidade **9 → 0 bolhas**), voltou para
  `rksA001` (✓ conferido) e encerrou: “todos os 2 personagens ESTRELA passaram;
  primeiro reativado” → “Roleta ESTRELA completa… encerrando worker” →
  “Worker parado”. Log: `captures/personagens_worker_roleta_estrela_r12.log`.
- **Teste do usuário + correção (29/12, 13h):** a execução real da GUI
  (13:05–13:11) mostrou cliques estranhos: o Pop-ups clicou no X claro do topo
  em **(1118,22)** e num X vermelho em **(1003,69)**, abrindo “Reabastecer
  Recursos”/evento; a tela ficou em carregamento e **Aliança, Coleta cidade,
  Treino, Construções e Coleta foram pulados**, mas o worker considerou “ciclo
  concluído” e trocou de personagem às 13:08:26. Correções: Pop-ups sem cliques
  em X de barra de eventos/topo, convite sem X confiável não conta como overlay
  nem é clicado; rotação começa pela estrela ativa; portão de ciclo completo
  (bloqueios/exceções/tela final inválida → repete no mesmo personagem até 3×;
  persistindo, encerra sem trocar).
- **Nova validação ao vivo com tarefas completas (13:21):** a leidian0 estava
  com `RKS Murok 2` ativo (2ª estrela). O bot **não trocou antes**: registrou a
  ordem `RKS Murok 2 → rksA001 → volta a rksA001`, começou pelo ativo e rodou
  Aliança (sem ajuda pendente), Coleta cidade (**9 → 0**), Treino (**4 campos**:
  T2/T2/T2/T1), tentou Construções e enviou a Coleta no mapa (**3/3 marchas**).
  Só então trocou para `rksA001`, confirmou o ✓ verde e iniciou as tarefas
  dele. O teste foi interrompido por mim após essa confirmação. O log está em
  `captures/personagens_worker_tarefas_antes_troca_r13.log`. Esse processo
  ainda usava o código anterior ao guarda do X vermelho (por isso o log contém
  os dois cliques em 1003,69); o guarda foi aplicado e testado em seguida.
- **Bug de visão encontrado no teste:** a cidade do `rksA001` era lida como
  mapa — o template `city_button` casava com o botão de **mapa** da cidade a
  **0.825** (limiar 0.80). Isso fazia `go_city`/Coleta cidade falharem no 1º
  ciclo do worker. Corrigido em `src/tasks/base.py`: limiar do `city_button`
  para **0.90** (no mapa real o score é **0.997**). Depois da correção, um ciclo
  só de Coleta cidade na mesma conta coletou **5 → 0 bolhas** no `rksA001`.
  A troca em si não dependia de `is_in_city` (usa o avatar direto, que abre o
  Perfil na cidade e no mapa).
- **Limitação:** a rolagem para >2 estrelas e o caso “sem estrelas/contagem
  inconsistente” estão cobertos por testes com frames sintéticos, não por uma
  conta real com mais estrelas. A lista descoberta/entradas automáticas não são
  gravadas no config. O ciclo completo dos **dois** personagens com o
  executável final (após o guarda do X vermelho) não foi reexecutado até o fim:
  o teste ao vivo com todas as tarefas foi interrompido após a troca para
  `rksA001`; o guarda do X vermelho e o portão de ciclo incompleto estão
  cobertos por testes (`tests/test_clear_ui_safety.py`,
  `tests/test_character_rotation.py`, `tests/test_worker.py`). Construções no
  `rksA001`/`Murok` não abriu o painel de upgrade nesse teste (“painel não
  apareceu — não clico às cegas”); a tarefa seguiu sem ação e o ciclo continuou.
  Na **conta nova** (2 personagens jovens, 29/12) a tela de Configurações tem
  layout diferente (“Personagens” na 1ª linha à direita); o ponto foi corrigido
  para procurar o rótulo em toda a grade e a lista abriu no teste do usuário.
- **Teste do usuário na conta nova (29/12, 16:53–17:10):**
  - **Treino com zoom validado ao vivo:** o bot aplicou o zoom, achou os 4
    campos recalibrados e iniciou o treino **T1 nos quatro** (Quartel, Campo de
    arqueiros, Estábulo e Oficina de cerco; logs “treino iniciado” às
    16:56:26, 16:57:35, 16:58:39 e 16:59:44) — o treino com zoom funcionou.
  - **Falha na troca:** a lista tinha **2 cartões ESTRELA**
    (`[-FD-]fDKing F1` ativo e `[-FD-]fDKing F2`) + 1 normal, mas o log dizia
    “seção ESTRELA tem 2 cartão(ões); li 1 estrela(s): FD-]fPKing F1” e, como
    a contagem não fechava, o bot não trocou. Causa: a deduplicação por
    semelhança/hash era aplicada também entre cartões da **mesma página**, e
    os nomes F1/F2 são quase idênticos (similaridade 0,84; hash a 4 bits).
  - **Correção:** cartões distintos da mesma página nunca são deduplicados (a
    deduplicação por `same_as` vale só entre páginas, após rolagem); sufixo
    numérico curto diferente (`F1`/`F2`, `Murok 2`/`Murok 3`) passa a
    identificar personagem diferente em `same_as`, no alvo, no ✓ verde, no
    ativo e na escolha do melhor match de nome (`sync_star_characters`). IDs
    longos continuam tolerando um dígito perdido do OCR. Fixture real:
    `tests/fixtures/character_list_f1_f2_l0.png`; testes de visão, descoberta,
    alvo, rotação e match de ativo. **Validação ao vivo (29/12, 18:24–18:44):**
    o F1 completou os 4 campos de treino e a troca **F1 → F2** foi confirmada
    pelo ✓ às 18:40:46. No F2 o treino foi barrado porque os campos estão em
    posições diferentes das do F1 (corrigido com a localização pela imagem —
    ver 3.5). **Falta rodar o ciclo completo F1 → F2 → F1 com o treino do F2**
    e o retorno ao F1.

**Riscos / próximos passos.**
- A lista descoberta não é persistida no config; entradas por personagem só
  persistem se o usuário/config já as tiver. Se quiser, adicionar um botão
  "Ler estrelas e salvar" na GUI.
- OCR de nomes pode variar; a identidade usa hash + comparação tolerante e
  respeita sufixo numérico curto diferente (F1/F2). Emoji/nomes muito
  diferentes do padrão podem exigir calibração; se a contagem não fechar, o
  bot continua fail-closed (não troca).
- Se o jogo mudar layout/diálogo, recalibrar as ROIs e capturar novos frames
  como fixtures.
- Próxima validação: rodar o worker final (com o guarda do X vermelho) até o
  fim nas duas estrelas, validar uma conta com >2 estrelas em campo e
  investigar por que Construções não abriu o painel de upgrade no
  `rksA001`/`RKS Murok 2` (CH/pontos herdados × nível real).

---

## 4. Checklist de templates e capturas

Assets atuais em `src/assets/pt/`: 39 PNGs (treino, coleta, busca, tropas,
topo). Os itens abaixo são **capturas PT 1280×720** com a GUI
(Configuração → Capturar template/recorte) ou recortes dos frames reais.

| Módulo | Já existe | Falta capturar | Onde usar |
|--------|-----------|----------------|-----------|
| Captcha | — | `captcha` (ou `verify`) real | Detecção sem depender só de OCR |
| Pop-ups | `close` | `confirm`, `claim`; fixtures reais (promo, login, Tropas, persistente) | Fechar recompensa com segurança |
| Aliança | `alliance_help_button` (embutido) | frame do toast (teste) | Confirmar ajuda por OCR |
| Coleta cidade | `city_bubble_*` (embutidos) | cidade de outra era | Bolhas em temas diferentes |
| Treino | todos os `train_*` + tiers | calibrar leidian1 (campos, vazio, tiers) | 4 campos + vazio + tier |
| Hospital | — | `hospital_wounded`, `heal`; `confirm` | Abrir Hospital/Curar |
| Missões | — | `quest`, `daily_quest`, `chapter_quest`, `claim` | Abrir painel/“Receber” |
| VIP/Taverna | — | `vip_chest`, `tavern_chest`, `tavern_open`, `claim` | Abrir baú/taverna |
| Construções | — | `upgrade` (se usar), `confirm`, botão de negação/gema; telas: pronto, sem recurso, em obra, diálogo, “Ir” | Fail-closed de obra |
| Pesquisa | — | `research`, `confirm`; painel da Academia e fila | Corrigir gate e iniciar |
| Escoteiros | — | `scout`/`explore` + confirmação | Abrir/enviar escoteiros |
| Bárbaros | `search_*`, `march` | `search_barbarian` | Selecionar bárbaro |
| Coleta | todos os `search_*`/`reunir`/`gather`/`troops_*` | painel com marcha de bárbaro/escoteiro | Não bloquear a coleta |

> Os embutidos (`alliance_help_button`, `city_bubble_*`, `login_start`) não
> aparecem em `TEMPLATE_CHOICES`, mas são carregados pelo matcher. O doctor
> lista `confirm, claim, upgrade, search, quest, heal` como críticos ausentes
> (o `search` é suprido por `search_buscar`/`search_lupa`).

---

## 5. Riscos transversais e regras de segurança

1. **Nunca gastar gemas.** Nenhum módulo deve clicar em “Comprar”, “Acelerar”,
   “Concluir com gemas”, “Instantâneo” ou “Insuficiente”. O fallback genérico
   `confirm/claim` → “qualquer botão azul” é o maior risco (Hospital, Missões,
   VIP, Pesquisa, Construções). Antes de ligar cada um: restringir OCR/template
   e **negar** esses textos.
2. **Confirmação de verdade.** “Painel sumiu”, “cliquei” ou “diff de pixels” não
   bastam. Confirmar por estado/timer/fila/lista (ex.: lista Tropas para marchas,
   ACELERAR para treino, timer de obra para Construções, item sumiu para
   missões).
3. **Sem cliques cegos.** Onde hoje há coordenada fixa (Hospital 0.70/0.78,
   Pesquisa 4 slots, Bárbaros 0.78/0.55), preferir template/OCR/constante
   validada. Se não reconhecer, **não clicar** e salvar frame.
4. **OCR em PT.** O Tesseract existe nesta máquina; em instalação limpa, o
   usuário precisa instalá-lo. Não há assets em `en` — módulos com OCR ficam
   menos confiáveis em inglês.
5. **Cooldowns.** Hoje só `train` (180 s). Recomendado para os parciais/
   pesados: `upgrade` 300 s, `research` 300 s, `heal` 120 s, `quests` 180 s,
   `vip_tavern` 180 s, `scout` 120 s, `barbarians` 60 s. No modo sequencial o
   worker reinicia a cada visita, então o cooldown só vale em ciclos múltiplos/
   paralelo.
6. **Zoom.** `upgrade` e `research` usam zoom; `train`, `heal`, `quests`,
   `vip_tavern` não. A Taverna é marcada com o zoom de `upgrade`, mas roda sem
   zoom — alinhar antes de usar. O `_after_build_reset` força zoom mesmo com
   `use_zoom=false`.
7. **Marchas.** Escoteiros e Bárbaros consomem vagas e aparecem na lista
   Tropas; a coleta lê essa lista e é fail-closed. Ligar os dois com orçamento
   e validar a lista mista.
8. **Overlays/transições.** O painel Tropas, painéis de busca e cards de nó
   podem ser confundidos com popups; `clear_ui` nunca deve fechar painel de
   treino/upgrade/Tropas. Salvar frame em falha.
9. **Variação de arte.** Como no painel Tropas (Madeira Trevas tinha 2 artes),
   outros temas/eras podem exigir novas variantes. O classificador é fail-closed.

---

## 6. Ordem de implementação sugerida

| Fase | Módulos | Entregável | Critério de aceite |
|------|---------|------------|--------------------|
| 0 (feita) | Sequência/prontidão/Treino + guardas | `sequence.py`, ordem no worker/GUI/CLI, readiness cobrindo todos, chaves de Treino, captcha antes de cada tarefa + no `tap_xy` + 2 leituras, popups com guarda de login/retorno honesto/between-phase, Construções MVP | `469+ testes`, `--plan`, smokes, build/release |
| 1 (parcial) | Captcha + Pop-ups | Feito: guarda antes de cada tarefa e no `tap_xy`, 2 leituras negativas, frame salvo, guarda de login, retorno honesto, limpeza antes do mapa, fixture real da Forja, testes. Falta: template real de captcha, `confirm`/`claim`, fixtures de busca/Tropas/persistência, limpeza no meio da cidade | Testes + pausa/retomada ao vivo; nenhum clique no desafio; captcha real capturado |
| 2 (MVP validado ao vivo; cadeia completa da Prefeitura em 30/12) | Construções | MVP fail-closed: só Prefeitura + cadeia real recursiva, 1 ação/ciclo, nega gemas/speedups, para em obra/fila, confirma por timer (ícone verde), recentraliza/reaplica zoom, cooldown 300 s; testes com frames reais | Bot iniciou **Quartel 10→11** ao vivo (timer 11:10:33, sem gemas/speedups); parada em fila validada; **falta um ciclo de sucesso completo após a correção do OCR do timer** |
| 3 | Pesquisa | Corrigir gate, capturar `research`, OCR de tecnologia/fila, negar gemas | Testes + 1 pesquisa ao vivo; fila/estado conferidos |
| 4 | Hospital, Missões, VIP/Taverna | Capturas + OCR restrito + negação; confirmar recompensa/cura; alinhar zoom da Taverna | Testes + validação ao vivo de cada um |
| 5 | Bárbaros, Escoteiros | `search_barbarian`, confirmar marcha, cooldown/orçamento; validar campo/`explore` | Testes + lista Tropas com marcha mista |
| 6 | Acabamento | Calibrar leidian1 (Treino), fixtures de outra era, HUD da Aliança | Ciclo completo ao vivo nas duas farms |
| 7 (feita; reteste ao vivo pendente) | Troca de personagens ESTRELA | `character_ui.py` + `switch_character.py` + rotação no worker + GUI (Configuração) + timeout 1800 s + limiar `city_button` 0,90 + portão de ciclo completo/estrela ativa primeiro + endurecimento do Pop-ups (X de topo e convite sem X) + **F1/F2 quase iguais: não deduplicar cartões da mesma página e respeitar sufixo numérico curto** | 430 testes; roundtrip antigo `rksA001 ↔ RKS Murok 2` com ✓ verde; worker r13 percorreu as tarefas completas; **conta nova: leitura ao vivo confirmou 2 estrelas, F1 completou os 4 campos e a troca F1 → F2 foi confirmada pelo ✓ (18:40:46); falta o retorno ao F1 no ciclo completo**; smokes 35/46 |
| 8 (feita; conferência/localização endurecidas em 30/12; falta reteste ao vivo) | Treino com zoom + layout de conta nova | `modules.train.use_zoom=true` por padrão; `TrainTask` respeita o módulo; Treino no grupo de zoom (antes de Construções); “Marcar campos de treino” e “Marcar lugar vazio” capturam na mesma vista; **referência do zoom + conferência pós-zoom + localização dos campos pela imagem**; **desde 30/12:** reset mapa → cidade e reaplicação **antes** de localizar, busca restrita à área jogável (0,12–0,88 w × 0,16–0,82 h), score individual ≥ 0,60 / média ≥ 0,70 / mínimo 2 campos / posições distintas, revalidação em captura nova, campo incerto **pulado** (`train_unconfirmed_fields` por personagem, em memória) até reconfirmar, validação do painel/tiers/TREINAR antes de clicar; “Personagens” procurado em toda a grade (conta nova: 1ª linha à direita) | 469 testes; GUI smoke 35 checks; **treino com zoom validado (29/12 16:55, 17:49 e F1 às 18:30): 4 campos T1**; conferência barrou o F2 e o reset 3× não alinhou (18:42); **localização automática no F2 validada manualmente (4/4; toque abriu o Quartel Nível 2)**; **30/12: mudanças de treino ainda não revalidadas ao vivo; falta rodar o worker completo no F2** |

**Por que essa ordem?** Primeiro o que protege a conta (captcha/popups e negação
de gemas nas Construções), depois os módulos que já têm fluxo/plano mais
maduro (Construções → Pesquisa, mesmo zoom), depois os heurísticos (Hospital/
Missões/VIP), por último os de mapa (Bárbaros/Escoteiros), que interagem com a
coleta. O Treino já está pronto; falta só calibrar a leidian1.

### Atualização 30/12 (a partir do run longo de 29/12)

- **Coleta no mapa:** (1) recurso bloqueado passou a ser medido no **centro
  real do ícone** (hit do template −20 px), não no layout fixo; limiares
  saturação < 70 ou pixels coloridos < 45%; após o toque, o **BUSCAR precisa
  acompanhar o ícone**; (2) fechamento do “Novas tropas” usa sinal **forte**
  (estrutura/título), com polling e X do cabeçalho guardado antes do back —
  validado ao vivo na leidian1 em 30/12; (3) `_await_march_sent` não confunde
  o mapa real com painel aberto; (4) o tutorial **“Conselheiro”** que cobre o
  card na leidian1 é detectado por OCR e avançado (4 toques → REUNIR);
  (5) HUD real do mapa é exigida após a marcha, com espera e nova tentativa.
- **Treino:** reset mapa → cidade/reaplicação **antes** de localizar; busca na
  área jogável; score ≥ 0,60, média ≥ 0,70, mínimo 2 campos; campo incerto é
  pulado e a pendência força nova localização no ciclo seguinte; painel/tiers/
  TREINAR validados antes de clicar.
- **Construções (cadeia da Prefeitura):** o jogo mostra “Taberna” (com B) e
  “Pedreira”; o mapa só tinha “taverna” (com V) e não conhecia Pedreira,
  Fazenda, Madeireira nem Mina de Ouro — por isso o bot fechava no 3º painel
  (“título do pré-requisito não reconhecido”). Foram adicionados todos os
  nomes da lista do usuário, a tabela `full_requirements` (Lv.2–25, diretos +
  transitivos), log da lista completa e validação fail-closed de cada prédio
  da cadeia. O nível da Prefeitura é corrigido pelo alvo do painel (leidian1:
  config 16 → jogo 6; config corrigido para 6). Título lido em ROI estreita,
  espera de banner (~10 s), painel direto **ou** seta verde após “Ir” (até
  12 s) e frames de debug em falha. **Validado ao vivo até a Taberna**; falta
  confirmar o passo Pedreira ao vivo.
- **Ainda falta:** rodar o worker completo com a build de 30/12 (coleta e
  treino), revalidar o Treino ao vivo, confirmar a cadeia até a Pedreira e, se
  o Quartel mudou de lugar/aparência,
  **remarcar os campos** na aba Treino para renovar `train_zoom_ref`.
  Persistir pontos/pendências entre reinícios e ter referência por personagem
  ficaram como recomendação (hoje tudo isso é só memória).

---

## 7. Decisões e respostas

**Respondidas pelo usuário (29/12):**
1. **Ordem:** começar por **Captcha/Pop-ups** e depois **Construções**.
2. **Construções:** MVP **só Prefeitura**; **rush pelo planner** (cadeia de
   pré-requisitos, nunca fillers); **nunca gemas/speedups**; **parar em fila
   cheia**. Quando a Prefeitura pediu “Ir → Hospital 16”, o usuário confirmou
   **seguir a cadeia do planner** (subir somente os pré-requisitos da
   Prefeitura, validando o prédio).
   **29/12:** como o Hospital 15→16 pediu “Ir → Quartel 11” (fora da lista
   direta do planner), o usuário autorizou **seguir a cadeia real do jogo**
   recursivamente (só pré-requisitos encadeados, nunca fillers).
3. **Capturas:** autorizado **fazer ao vivo**.

**Ainda em aberto:**
1. **Pesquisa:** qual prioridade de tecnologia? (podemos usar a ordem de
   `city_hall.json` ou você define uma lista.)
2. **Próximo módulo depois de Construções:** Pesquisa (recomendado, mesmo zoom)
   ou Hospital/Missões/VIP?
3. **Captcha real:** se o desafio aparecer, o frame será salvo em
   `logs/verificacao_*.png`; enviar esse frame para extrairmos o template real.

---

## 8. Critérios de aceite por módulo

Um módulo só entra no ciclo como **Pronto** quando:

- tem fluxo documentado (passos, pré-requisitos, templates/pontos na GUI);
- **não** tem clique cego em área de compra/gemas; nega explicitamente
  Comprar/Acelerar/Instantâneo/Insuficiente quando aplicável;
- confirma sucesso por estado/fila/timer/lista (não por “cliquei”);
- tem testes unitários/fixtures e, quando depende de tela, **validação ao vivo**
  com log em `captures/`;
- está coberto por `readiness`, `_instance_run_flags` e `--plan`;
- foi validado com o modo sequencial (finaliza a instância ao fim do ciclo).

**Validação rápida de prontidão:**

```bash
python -m src.cli --plan            # ordem ativa + pendências (sem emulador)
python -m src.cli --plan leidian1
python -m src.cli --doctor --quick
python -m pytest -q                 # suíte completa
```
