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

> **Estado, riscos e plano de cada módulo:** [docs/PLANO_MODULOS.md](docs/PLANO_MODULOS.md).
> Para ver a sequência ativa e o que falta **sem abrir o emulador**:
> `python -m src.cli --plan` (ou `--plan Farm_2`). Na GUI, a aba **Central**
> mostra **“Ordem ativa: …”** abaixo dos cartões.

| Módulo | Status | Como funciona | Pré-requisito |
|--------|--------|---------------|---------------|
| **Treino** | ✅ Pronto (calibrado na leidian0) | Fluxo completo: campo → vazio → campo, tier T1–T5, TREINAR com confirmação e retry; cooldown 180 s. A prontidão agora usa as chaves reais (`archery_range`/`siege_workshop`) e exige ao menos 1 campo marcado | Marcar os 4 campos + lugar vazio na aba Treino; calibrar tiers. A leidian1 ainda está sem marcações |
| **Coletas (mapa)** | ✅ Pronto | **5 filas**, cada uma com **recurso + nível** (pode repetir o mesmo recurso, ex.: 3× Madeira). Cidade → mapa → lupa → recurso → zera o nível e sobe até o escolhido → BUSCAR → marcha; se não houver campo no nível, tenta os níveis abaixo. Antes de enviar, lê a lista **Tropas** e identifica o que já está coletando **por recurso** (barras verdes + miniaturas; "a caminho" pelo texto do alvo): envia **só as filas que faltam**; se todas as filas marcadas já estiverem ativas, volta à cidade e **hiberna** pelo tempo sorteado na faixa | Filas marcadas na aba Coletas + templates |
| **Coleta na cidade** | ✅ Pronto | Na cidade, reconhece as bolhas de recurso (milho/comida, tora/madeira, pedra, moeda/ouro) pelo **ícone dentro do cartão** — funciona tanto com o cartão bege quanto com o branco (as bolhas pulsam) — e toca **uma vez por tipo**: no jogo, 1 toque coleta todas as bolhas daquele recurso (validado ao vivo: 3 comidas, 2 pedras, 2 madeiras e 2 ouros sumiram, um tipo por toque). Redetecta ao fim de cada passada, só repete para o que ficou e nunca clica onde a bolha já sumiu. Não confunde com setas de upgrade, treino ou balões de texto; só age com a HUD da cidade (martelo/globo) e fora da tela de login | Módulo **Coleta cidade** ligado (novo padrão: ligado; aparece em **Bot → Central → Módulos**). Não precisa capturar template |
| **Aliança (ajuda)** | ✅ Pronto | No canto inferior direito, quando há ajuda pendente, aparece a bolha branca com o **aperto de mão** (Ajuda da Aliança) e um badge vermelho. O bot reconhece o aperto de mão pelo ícone (template embutido — não confunde com o badge vermelho do menu azul), toca **uma vez** e o jogo **ajuda todos os membros de uma vez** (toast “Você ajudou todos os membros.”); o widget some. Confirma pelo toast e/ou pelo desaparecimento do botão. Se o toque for engolido, repete uma vez; se não confirmar, **não** declara sucesso. Não abre painel nem procura “Ajudar tudo” (nessa versão o toque já ajuda todos) | Módulo **Aliança** ligado (novo padrão: ligado) e a conta estar em uma aliança. Não precisa capturar template |
| **Pop-ups** | ✅ Pronto (sempre ativo) | Fecha X por **forma** (cinza/branco/dourado/vermelho), cor ou template; promo/loja só com **back** (validado ao vivo em “ESPECIAIS DA FORJA”); não mexe em treino/upgrade/Tropas; guarda de login; se o popup persistir, avisa e **não** declara sucesso; roda de novo antes do mapa | `close`; `confirm`/`claim` ajudam em recompensa |
| **Personagens estrela (troca automática)** | ✅ Pronto | No jogo: **avatar → Perfil → Configurações → Personagens**. Lê os cartões da seção **PERSONAGENS ESTRELA** (estrela dourada), ignora os normais, e processa um ciclo completo em cada estrela, na ordem da lista; ao fim **reativa a primeira** e encerra a instância (o modo sequencial fecha o emulador e vai para a próxima). Cada troca é confirmada relendo a lista e exigindo o **✓ verde** no cartão do alvo; nunca clica em NÃO nem em personagem normal. Se não houver estrela/lista ilegível, não troca e segue com o ativo | Ligar **Configuração → Personagens estrela** + Tesseract. Não precisa marcar slot |
| **Construções (Prefeitura)** | ⚠️ Parcial — **MVP validado ao vivo** | **Rush da Prefeitura pela cadeia real do jogo:** segue “Ir” recursivamente (ex.: Hospital 16 → Quartel 11), validando cada prédio pelo título; nunca fillers; OCR do painel real; clica **só** em “Aprimorar”, uma vez; **nunca** “Instantâneo/Acelerar/Comprar” como allow; para sem seta verde (obra/fila); confirma pelo **timer de obra** (ícone verde ancorado); recentraliza a câmera e reaplica o zoom; cooldown 300 s. **Ao vivo:** o bot iniciou o **Quartel 10→11** (timer 11:10:33, recursos caíram) sem gemas/speedups; a confirmação do timer falhou na execução (ROI) e foi corrigida/testada no frame real — falta um ciclo de sucesso completo pós-correção | Marcar Prefeitura (no zoom do módulo) + **Nível atual da Prefeitura** + Tesseract. Ver seção 3.9 do plano |
| **Hospital** | ⚠️ Parcial | Heurística de cruz vermelha + fallback de botão azul; o ponto do Hospital ainda não é usado pelo task | `hospital` marcado + `hospital_wounded`/`heal`/`confirm` (ver plano) |
| **Missões** | ⚠️ Parcial | Badge vermelho lateral; fallback de botão azul (risco de “Ir”) | `quest`/`daily_quest`/`chapter_quest` + `claim` (ver plano) |
| **VIP / Taverna** | ⚠️ Parcial | Badge do VIP/taverna; sem `vip_chest` o VIP não abre; Taverna com zoom divergente | `vip_chest`/`tavern_*`/`claim`; alinhar zoom (ver plano) |
| **Bárbaros** | ⚠️ Parcial | Cliques por posição (ícone com 3 referências conflitantes); sem confirmação de marcha/cooldown | `search_barbarian`; confirmar marcha; orçamento (ver plano) |
| **Pesquisa** | ❌ Incompleto | **Gate bloqueia:** `can_run` exige o botão PESQUISAR visível na cidade, mas ele só aparece dentro da Academia; cliques em slots fixos | Corrigir gate + `research`/`confirm` + OCR de tecnologia/fila (ver plano) |
| **Escoteiros** | ❌ Incompleto | Inerte sem template; `can_run` só aceita `scout`/`explore`; sem confirmação de envio | `scout`/`explore` + marcar campo; alinhar gate no MVP |
| **Captcha** | ⚠️ Só detecção | Templates **ou** OCR de fallback; **pausa para resolução manual**. O worker confere a verificação **antes de cada tarefa** e o `tap_xy` também bloqueia toques sobre o desafio (com throttle); só retoma após **2 leituras negativas**; ao detectar salva `logs/verificacao_*.png` para extrair um template real | Capture um template real de `captcha`/`verify`/`verification` (quando o desafio aparecer) |

Na GUI você liga/desliga qualquer módulo pelos checkboxes **Módulos**. O bot só
desliga automaticamente o que não tiver pré-requisito nesta sessão (ex.: Treino
sem campo marcado, Construções sem Prefeitura, Escoteiros sem template) e avisa
no console. O painel **Pronto para rodar** cobre **todos** os módulos ativos
(Aliança, Coleta cidade, Hospital, Missões, VIP/Taverna, Bárbaros e os demais)
e mostra um aviso para os módulos parciais/incompletos.

---

## Multi-instância (modo sequencial por padrão)

No modo sequencial, o bot processa **uma instância por vez**:

1. abre a instância no LDPlayer (se estiver fechada) e espera o ADB/boot;
2. abre o Rise of Kingdoms; se aparecer **"Toque para Iniciar"**, toca para entrar;
3. roda um ciclo da instância (ajuda → coleta cidade → treino → demais módulos → coleta);
4. **fecha a instância** no LDPlayer e passa para a próxima;
5. depois de todas, sorteia um tempo entre `gather_hibernate_minutes` e
   `gather_hibernate_max_minutes`, espera com os emuladores fechados e recomeça
   a rodada.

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
**Central · Treino · Construções · Coletas · Hibernação · Configuração**.

- **Central** — **Central de controle** e **Módulos**:
  - **Próximo passo** dinâmico: o que falta para o bot ficar pronto (ou "Tudo pronto — clique em ▶▶ Iniciar todas")
  - **▶▶ Iniciar todas** (modo sequencial: abre, roda e fecha uma instância por vez), **▶ Só esta** e **■ Parar**
  - **✨ Ativar recomendados**: liga em um clique os módulos seguros (Pop-ups, Coleta cidade, Aliança) e os que já têm pré-requisitos (Treino se há campos/templates, Coletas se há recursos marcados)
- **Módulos**: cards com status (Pronto/Parcial/Incompleto) de todos os módulos (Treino, Construções, Coletas, Coleta cidade, Hospital, Missões, VIP, Aliança, Pesquisa, Escoteiros, Bárbaros, Pop-ups)
  - **Pronto para rodar**: valida os pré-requisitos dos módulos ativos (farm selecionada, campos de treino, recursos de coleta, templates…) com ✔/⚠/✖. O botão **Verificar** escreve as pendências no console
- **Treino** — marcar os 4 campos, lugar vazio, tier por prédio, calibrar ícones T1–T5
- **Construções** — marcar Prefeitura, Academia, Hospital, Taverna, Campo de escoteiros etc.
- **Coletas** — **5 filas de marcha**, cada uma com **recurso** (Comida/Madeira/Pedra/Ouro) e **nível** (1–12). Marque as filas que o bot deve enviar; pode repetir o mesmo recurso (ex.: 3× Madeira) — cada fila marcada envia 1 marcha. Antes de enviar, o bot confere a lista **Tropas** e envia só as filas que ainda não estão coletando
- **Hibernação** — faixa de pausa **mín–máx** em minutos (padrão **5–10**): a cada rodada o bot sorteia um tempo dentro da faixa. `0` desliga. Mostra também a ordem do ciclo
- **Configuração** — Testar ADB, Ajustar 1280×720, Capturar template, Diagnóstico, Teste seco, Acordar tela
- Atalho **Ir para o Bot →** no topo, para pular os passos já configurados
- **Console ao vivo**: cada tap, status e erro — com nível, cor e filtro (veja abaixo)

> **Onde ficam as coletas?** Passo **Bot** → aba **Coletas** (no topo, ao lado de
> Treino/Construções). São **5 filas** com recurso + nível; a hibernação fica na
> aba **Hibernação**. Em telas muito baixas, as abas rolam internamente.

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
6. Aba **Coletas**: marque as **filas** que o bot deve enviar e, em cada uma,
   escolha o **recurso** (Comida/Madeira/Pedra/Ouro) e o **nível** (1 a 12). Pode
   repetir o mesmo recurso (ex.: 3× Madeira). O bot zera o nível antes de subir
   até o escolhido e, se não houver campo naquele nível, tenta os níveis abaixo
   até o 1.
7. Aba **Hibernação**: escolha a faixa **mín–máx** em minutos (ex.: 5 e 10). A
   cada rodada o bot sorteia um tempo dentro dela; `0` desliga.
8. Marque os módulos desejados e clique em **Iniciar**

### Ordem do ciclo

Cada rodada executa, nesta ordem:

1. **Segurança:** verificação/captcha e pop-ups (só agem se houver algo aberto)
2. **Ajuda da aliança**
3. **Coleta de recursos na cidade** (bolhas)
4. **Treino**
5. **Demais módulos de cidade, sem zoom:** Hospital → Missões → VIP/Taverna
6. **Módulos de cidade com zoom:** Construções → Pesquisa
7. **Mapa:** Escoteiros → Bárbaros (se ligados)
8. **Coleta no mapa** (a última)

**Por que:** a ajuda é 1 toque e as bolhas podem sumir quando a cidade é
mexida; o treino vem depois da coleta (ordem pedida). Entre os “demais”,
Hospital/Missões/VIP rodam na vista normal e Construções/Pesquisa usam zoom —
ficam juntos no fim da cidade para o bot não ir ao mapa e voltar só para
trocar o zoom. Escoteiros/Bárbaros usam marchas e a coleta lê a lista Tropas;
por isso vêm antes, com orçamento/cooldown, e a coleta é sempre a última.

A ordem é definida em **um lugar só** (`src/engine/sequence.py`) e usada pelo
worker, pelos cartões da GUI, pela linha **“Ordem ativa: …”** (aba Central),
pelo log (`Ordem do ciclo: …`) e por `python -m src.cli --plan`. O captcha é
conferido **antes de cada tarefa** (não só no início do ciclo): se a
verificação aparecer no meio, o bot pausa em vez de clicar no desafio.

No **modo sequencial**, ao terminar a coleta a instância é finalizada: o worker
encerra, o bot **fecha o emulador** e passa para a próxima. Se a coleta não agiu
(sem filas, incerta ou falhou), a instância também é finalizada ao fim do ciclo —
a próxima rodada, depois da hibernação, tenta de novo. Se a troca automática de
personagens ESTRELA estiver ligada, a instância só é finalizada depois de o bot
passar por **todas as estrelas**, reativar a **primeira** e confirmar o ✓ verde;
aí o emulador fecha e o sequencial abre a próxima instância. O limite de tempo
da visita é ampliado automaticamente (`sequential_visit_timeout_switch_s`,
padrão 1800 s). No **modo paralelo**, o ciclo se repete e o worker hiberna
conforme a coleta.

A coleta **não** é mais bloqueada por uma ação na cidade: antes o mapa só rodava
quando nenhuma tarefa de cidade tinha agido; agora o ciclo inteiro roda na mesma
rodada.

### Troca automática de personagens ESTRELA

Ligue em **Bot → Configuração → Personagens estrela** (ou
`instances.<nome>.switch_characters = true`). O bot lê a lista no jogo a cada
rodada:

1. **avatar → PERFIL DO GOVERNADOR → engrenagem Configurações → bloco
   Personagens** (o avatar abre o perfil tanto na cidade quanto no mapa);
2. rola a lista, confere a contagem do cabeçalho **PERSONAGENS ESTRELA** e
   coleta só os cartões com **estrela dourada** (nome por OCR e impressão
   digital do cartão para não duplicar ao rolar). Personagens normais (estrela
   cinza) nunca são clicados;
3. se o primeiro da lista não for o ativo, toca no cartão → diálogo
   **“Entrar com este personagem?”** → **SIM** (botão ciano; o **NÃO** vermelho
   nunca é alvo) → espera o splash/login (“Toque para Iniciar”) e a cidade; o
   pop-up **INFO → CONFIRMAR** (ex.: muralha) é confirmado pelo texto;
4. relê a lista e exige o **✓ verde** no cartão do alvo para considerar a troca
   feita;
5. roda o **ciclo completo** nesse personagem (módulos ativos, com a config
   dele);
6. repete para cada estrela; ao terminar, **volta para a primeira**, confirma o
   ✓ verde e encerra a instância. No modo sequencial o emulador fecha e o bot
   vai para a próxima.

**Config por personagem:** se `characters` tiver uma entrada com o mesmo nome
(comparação tolerante a ruído de OCR), o bot usa o CH/pontos/filas/treino dessa
entrada; se não houver, cria uma entrada em memória herdando os padrões da
instância. A lista descoberta **não é gravada** no config automaticamente.
Estrelas fora da lista do jogo não entram na rotação.

**Quando não troca:** sem nenhuma estrela, ou se a contagem do cabeçalho não
fechar com os cartões lidos, o bot não troca e roda só o personagem ativo. Se a
troca não for confirmada, ele **não** roda tarefas no personagem incerto e
encerra a rodada; na próxima, relê a lista. A ordem é a da lista do jogo; os
campos antigos `loops_per_character`/slots manuais não são mais usados.

**Tempo:** cada troca inclui carregar o reino (~1 min) e reler a lista; por isso
o modo sequencial amplia o limite da visita para
`sequential_visit_timeout_switch_s` (padrão **1800 s**) quando a troca está
ligada. O botão **Parar** interrompe a visita e fecha a instância.

### Hibernação / pausa entre rodadas

A faixa fica na aba **Hibernação** (dois campos: **mínimo** e **máximo** em
minutos) e em `gather_hibernate_minutes` / `gather_hibernate_max_minutes` no
`config.json` (padrão **5–10**; `0` desliga; máximo 720). Config antiga com só
`gather_hibernate_minutes` continua com tempo fixo (máximo = mínimo).

**Sorteio:** a cada rodada o bot sorteia um tempo entre o mínimo e o máximo
(passos de 0,1 min) — ex.: faixa 5–10 → 6,4 min numa rodada, 9,1 na outra. Se
mínimo = máximo, o tempo é fixo. O console mostra o tempo sorteado e a faixa
(ex.: `Hibernando por 7,3 min (faixa 5–10 min)`).

**No modo sequencial (padrão):** ao final do ciclo de cada instância (depois da
coleta), o worker encerra, o bot **fecha o emulador** e passa para a próxima
instância. Depois de todas, ele sorteia o tempo, espera com os emuladores
fechados e recomeça. Exemplo com 3 filas e 3 vagas: envia as 3 marchas e fecha;
ao reabrir, se ainda estão coletando, não reenvia e já fecha de novo — só manda
novas filas quando as marchas retornarem. Havendo **1 fila ativa** e 3 marcadas,
ele envia as outras 2 (deixando as 3 vagas preenchidas) e só então fecha. Com
`0` (faixa 0–0), não espera entre rodadas (reabre e confere em seguida).

**Não reenvia o que já está coletando — e preenche as vagas livres:** antes de
coletar, o bot abre a lista **Tropas** (botão azul do widget de marchas, canto
superior direito) e identifica **cada recurso** que já está ativo:
- linhas **"Coleta mm:ss"** → a barra verde dá a linha e a **miniatura do nó**
  (fazenda/comida, toras/madeira, pedreira/pedra, mina/ouro) dá o recurso.
  O jogo desenha a miniatura conforme o **tema/era da conta**: há os templates
  do tema "Idade do Aço" (ex.: leidian0) e as variantes `troops_*_dark.png`
  do tema "Idade das Trevas" (ex.: leidian1, nós tan/ruínas). A Madeira escura
  tem **duas artes** já observadas em campo (`troops_wood_dark.png` e
  `troops_wood_dark2.png`) — a segunda foi extraída do frame real que falhou
  em 19:02 (`logs/gather_list_debug.png`, score 0,671 na primeira). O
  classificador usa a variante de maior score;
- linhas **"A caminho de coletar"** → o recurso vem do texto do alvo
  ("Nv. 2 Terra de Cultivo", "Campo Madeireiro", "Depósito de Pedra/Ouro").

Com os recursos ativos em mãos, ele envia **somente as filas marcadas que ainda
não estão coletando** (ex.: Comida/Madeira/Pedra marcadas e Madeira ativa →
envia Comida e Pedra). Se **todas as filas marcadas** já estiverem ativas, não
envia nada, volta à cidade e hiberna; no modo sequencial o emulador é fechado e
a rodada termina. Se alguma linha de coleta não for reconhecida
(miniatura/OCR), ele **não envia às cegas**: registra o motivo, salva
`logs/gather_list_debug.png` e espera o próximo ciclo.

> **Validação ao vivo (leidian1, 19:11):** painel com 2 de 3 vagas (Comida e
> Madeira) → leu `Comida 1, Madeira 1` sem linha desconhecida → enviou só a
> fila Pedra nv.1. O painel de marcha não fechou na hora, mas a releitura da
> lista mostrou `3 coleta(s) ativa(s) (2 coletando, 1 a caminho) — Comida 1,
> Madeira 1, Pedra 1` → `1 fila(s) restante(s) enviada(s) (confirmadas na
> lista)` → `Rodada concluída — encerrando worker para fechar o emulador.`
> A conta ficou com **3/3** ativas (`captures/leidian1_3de3.png` e
> `captures/leidian1_tropas_3de3.png`).

> **As filas são por farm e por fila:** a aba **Coletas** edita a farm selecionada
> no topo (FARM). Cada fila marcada envia **1 marcha**; pode repetir o mesmo
> recurso (ex.: 3× Madeira). Ex.: se a Farm_2 tem só 1 fila marcada, o bot envia
> 1 marcha por rodada, mesmo que a conta tenha 3 vagas (widget "1/3"). O log de
> início lista as filas marcadas e avisa quando há menos de 3. Para preencher as
> 3 vagas, marque 3 filas (Comida/Madeira/Pedra, ou 3× Madeira etc.) com esta
> farm selecionada.

**No modo paralelo (`"sequential_instances": false`):** o worker dorme X minutos
após a coleta com o emulador aberto (comportamento antigo) e também não reenvia
enquanto houver coleta ativa; com `0`, verifica no ciclo normal (`idle_sleep_s`).

O botão **Parar** interrompe a rodada/hibernação na hora, encerra o worker e
fecha a instância atual. O valor é lido quando o worker inicia: depois de mudar
o campo, clique em **Parar** e **Iniciar** novamente para valer na próxima
rodada.

---

## Ver a ordem e testar um módulo por vez (CLI)

**Sem abrir o emulador**, veja a ordem ativa e o que falta em cada módulo:

```bash
python -m src.cli --plan              # instância habilitada (ou a primeira)
python -m src.cli --plan leidian1     # uma instância específica (nome ou label)
```

Saída típica (leidian0):

```
== Ordem do ciclo — LDPlayer (leidian0) ==
Ordem ativa: Verificação/captcha → Pop-ups → Aliança → Coleta cidade → Treino → Coleta

1. Verificação/captcha [segurança]
  ✔ sempre ativo — templates captcha/verify/verification ou OCR ...
...
5. Treino [cidade]
  ✔ Campos de treino — 4/4 campos marcados.
  ✔ Lugar vazio (desmarcar) — Marcado.
...
Nenhuma pendência bloqueante nos módulos ativos.
```

- `✔` pronto · `⚠` funciona, mas fica menos confiável · `✖` impede o módulo de rodar.
- Módulos parciais/incompletos (Construções, Pesquisa, Hospital, Missões,
  VIP/Taverna, Bárbaros, Escoteiros) aparecem com um aviso e o link do plano.
- Módulos sem template obrigatório: `popups`, `city_collect` (ícones das bolhas
  embutidos), `alliance` (aperto de mão embutido), `barbarians`, `gather`.
- No bot rodando, o console mostra o mesmo motivo quando um módulo fica parado:
  `… Treinar tropas: Campos de treino: Marque os 4 campos na aba Treino...`

**Rodar só alguns módulos** (emulador e jogo já abertos; `--once` encerra ao fim
do ciclo):

```bash
python -m src.cli --serve leidian0 --only gather,popups --once
```

O `--only` liga só as tasks listadas (pop-ups é sempre incluído); sem `--once` o
worker continua rodando até o botão Parar/Ctrl+C. Para ver a ordem ativa na
interface, use a linha **“Ordem ativa: …”** na aba Central.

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
python -m src.cli --plan            :: ordem do ciclo + pendências dos módulos (sem abrir emulador)
python -m src.cli --plan Farm_2     :: o mesmo para uma instância específica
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
  "gather_hibernate_minutes": 5,
  "gather_hibernate_max_minutes": 10,
  "sequential_instances": true,
  "sequential_visit_timeout_s": 600,
  "sequential_visit_timeout_switch_s": 1800,
  "tasks": { "popups": true, "train": true },
  "modules": { "train": { "use_zoom": false }, "upgrade": { "use_zoom": true } }
}
```

Por instância (`leidian0`, …): pontos de prédios, campos de treino, `empty_click`,
personagens, filas de coleta. Para a troca automática: `switch_characters`
(ligado pelo checkbox da GUI), `switch_wait_s` (padrão **120 s**; o código usa
no mínimo 120 s para o carregamento do reino) e `characters` (entradas
opcionais por personagem, casadas pelo nome). `loops_per_character` e
`slot_index`/`tap_point` são legado e não são usados pela troca ESTRELA.
Exemplo comentado: `config.example.json`.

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
Com a troca ESTRELA ligada, antes do ciclo o worker lê a lista de personagens e,
a cada ciclo completo, troca para a próxima estrela; ao fim reativa a primeira e
só então encerra a visita.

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
| Cidade lida como mapa / Coleta cidade "vista da cidade indisponível" | O botão de **mapa** da cidade casava com o template `city_button` a ~0.825 (limiar antigo 0.80) | Corrigido: limiar do `city_button` subiu para **0.90** (mapa real ~0.997); a troca de personagens também não depende de `is_in_city` (toca o avatar direto). Rode `--probe` para conferir `Tela:` |
| Troca de personagens não abre a lista / fica voltando | OCR de "Personagens" falhou ou a tela de Configurações foi lida como Perfil (banner "Governador ...") | Corrigido: `looks_like_profile` exige "PERFIL" ou rótulos da barra do perfil; há pontos visuais de fallback para a engrenagem (1085,590) e o bloco Personagens (336,371). Veja `logs/troca_timeout_*.png` / `logs/personagem_alvo_*.png` |
| Troca demora e estoura o tempo | Carregar o reino após SIM leva ~70–90 s | `switch_wait_s` padrão **120 s** (o código usa no mínimo 120 s); com troca ligada o modo sequencial usa `sequential_visit_timeout_switch_s` (**1800 s**) |
| Janelas do ADB piscando ao rodar o `.exe` | Subprocessos sem `CREATE_NO_WINDOW` | Corrigido: todos os subprocessos (ADB, ldconsole, workers e OCR) rodam escondidos |
| Treino "roda duas vezes" e depois vai para a coleta | Não é treino duplicado: o ciclo seguinte reabre os 4 campos só para confirmar "já treinando" (`ícone >>`) | Agora o Treino tem **cooldown de 180s** (`task_cooldowns_s` no config) e o "desmarcar" checa a seleção só perto do campo — o 2º ciclo não reabre os campos e a coleta roda em seguida |
| Treino clicava no botão de informações de **outro campo** (ex.: Estábulo) ou o menu radial de um campo atrapalhava o próximo | O menu radial (info / >> / treinar / alvo) fica aberto na cidade e o clique no campo seguinte podia cair num botão dele. Ao clicar num campo com tropa pronta, o 1º toque abre a coleta/UI. O “ponto vazio” também podia cair num prédio, e o retry antigo dava falso positivo nas bolhas de treino (gastava ~30 s antes do 1º campo) | Corrigido: sequência **campo → vazio → campo** (o 1º toque pode abrir a coleta; o clique no vazio fecha; o 2º toque abre o treino). Limpa a UI antes do loop, antes de cada campo e antes de reclicar (painel de treino fecha com back/X, popup/recompensa com `clear_ui`, menu radial fecha no vazio). O ponto “vazio” é validado: só clica se o patch parecer terreno (não prédio/botão/painel). Removido o retry ruidoso. Validado ao vivo: começou com um menu radial aberto, foi limpo e passou por Quartel → Campo de arqueiros → Estábulo com a sequência, sem cliques errados |
| REUNIR não reconhecido / BUSCAR retry clica errado | `find_search_buscar` (cor) pegava o botão **REUNIR** em ~0.68w como se fosse BUSCAR (faixa antiga até 0.70w); o retry abria "Novas tropas" e o REUNIR sumia | Corrigido: BUSCAR só é aceito na faixa central (0.38–0.62w). Pós-BUSCAR o bot vai direto ao REUNIR por template (validado ao vivo: score 0.81 em 931,478) e envia a marcha |
| Na leidian1 o bot não achava o **REUNIR** mesmo com o card na tela (na leidian0 funcionava) | Três causas somadas: (1) o card do nó leva ~2 s para abrir e o bot olhava uma vez só (0,55 s) e já clicava no nó; (2) o nó na leidian1 fica em ~(600,335) (`0.47w,0.465h`), e o clique em (640,345) errava; (3) o detector de "painel de busca aberto" dava falso positivo no **card** (o slider aceitava `light > 0,08`: o card cobria ~0,32 sobre o mapa verde; e o BUSCAR por cor achava um azul falso em y≈561) — o bot reclicava BUSCAR e fechava o card. O bloqueio de painel também rodava antes do template | Corrigido: o bot **espera o card por até ~5 s** antes de clicar no nó; tenta o **template do REUNIR antes** do bloqueio de painel; o slider exige painel claro de verdade (`light > 0,45`; painel real ~0,60, card ~0,32); o BUSCAR por cor só procura em y 0,58–0,76; se o card ainda não aparecer após ~5 s, o bot considera que não há campo naquele nível e tenta o nível abaixo — **não clica mais no mapa às cegas** (o clique fora do nó abria o card de terreno “Desocupado”; ver a linha da marcha para terreno vazio). Diagnóstico: frames `logs/reunir_debug_apos_buscar.png` e `reunir_debug_miss.png`. Validado ao vivo na leidian1: BUSCAR fechou → `match reunir 0.803 (931,478)` → Novas tropas (0,77) → Marchar (0,98) → **marcha enviada (Madeira nv.2)**, 1/1 fila; depois detectou a coleta ativa e não reenviou |
| Quero escolher o recurso e o nível de **cada fila** / pausar após coletar | Antes a aba Coletas tinha um cartão por recurso (não dava para ter duas filas do mesmo recurso) e a hibernação era um valor fixo | Agora a aba **Coletas** tem **5 filas**, cada uma com **recurso + nível** (pode repetir o mesmo recurso, ex.: 3× Madeira); cada fila marcada envia 1 marcha. A hibernação foi para a aba **Hibernação**, com faixa **mín–máx** (`gather_hibernate_minutes` / `gather_hibernate_max_minutes`, padrão **5–10**): a cada rodada o bot sorteia um tempo dentro da faixa. `0–0` desliga |
| 1ª fila de coleta falha em "painel de busca não abriu" logo depois de abrir o mapa | A HUD do mapa demora a aparecer após o clique; o bot assumia o mapa quando o martelo sumia, mesmo sem lupa/castelo na tela. Aí a coleta tocava no layout da lupa (60,541), que **na cidade cai sobre o botão do martelo** | Corrigido: `go_map` só declara o mapa aberto com sinal REAL e ESTRITO da HUD (lupa por template >=0.75 ou botão castelo); espera até 90 s no boot a frio e, se não confirmar, retorna falha e tenta de novo no próximo ciclo — nunca "assume". O fallback de layout da lupa continua em (60,541), mas `_open_search` e a checagem de marchas ativas só agem com o mapa confirmado; o match folgado (0.68) foi removido porque casava com o martelo na cidade |
| 2ª instância/emulador lento: BUSCAR "não fecha" e o bot clica em lugar errado | O retry do BUSCAR re-detectava o botão por cor e achava um blob azul errado (ex.: 520,561); o painel pode levar mais de 1,5 s para fechar (ou ficar aberto quando não há campo no nível) | Agora o bot espera o painel fechar (até 4 s, depois +3 s) e, se precisar, reclicla no MESMO ponto validado do BUSCAR. O Marchar também ganhou mais tolerância (6,5 s) em instâncias lentas |
| Depois de hibernar, o bot reenviava as filas que já estavam coletando | O worker rodava a coleta de novo sem consultar as marchas ativas do jogo; ao liberar uma vaga, mandava outro recurso repetido | Corrigido: antes de enviar, o bot **confirma o mapa**, abre a lista **Tropas** e identifica o que já está coletando **por recurso** (OCR + barras verdes + miniaturas). Ele envia **só as filas que faltam**; se todas as marcadas já estão ativas, não envia e a rodada termina (no modo sequencial o emulador é fechado; no paralelo o worker hiberna de novo pelos X minutos). O widget de marchas só é tocado com o mapa confirmado. Validado ao vivo: 3/3 coletando → não enviou → fechou/hibernou → revalidou |
| Na 2ª instância uma fila já estava coletando e o bot fechou a rodada como se não houvesse mais filas, mesmo com 3 vagas de marcha | Duas coisas: (1) o bot tratava “qualquer coleta ativa” como “não enviar nenhuma fila” — uma Madeira coletando bloqueava Comida/Pedra; (2) a Farm_2 estava com **só Madeira T2 marcada** na aba Coletas (a leidian0 tinha 3: Comida/Madeira/Pedra T2). O widget “1/3” mostra as vagas de marcha da conta, não as filas marcadas | Corrigido: o bot identifica as coletas ativas **por recurso** (barras + miniaturas; “a caminho” pelo texto do alvo) e envia **só as filas que faltam**; se todas as marcadas já estão ativas, espera. O log de início agora lista os recursos marcados e avisa quando há menos de 3. **As filas são por farm**: marque na aba Coletas com a farm selecionada no topo. Validado ao vivo na leidian0: 3/3 ativas → “Comida 1, Madeira 1, Pedra 1” → não reenviou; na leidian1: 1 ativa + 2 marcadas → enviou só as 2 restantes |
| O bot mandou uma marcha comum para um terreno vazio (card “Desocupado”) ao buscar um recurso sem nó no nível (visto no **ouro nv.1**) | O BUSCAR fechava o painel mesmo sem resultado; o fallback clicava o centro do mapa, abria o card de terreno vazio e o template **REUNIR** casava (0,82) no botão **Marcha** do card — aí seguia “Novas tropas” e enviava a marcha para X:1051 Y:1065 | Corrigido: antes de clicar em REUNIR o bot valida o card por OCR (`Ponto de recurso`/`Reservas`/`Coletor`/`Nível` = recurso; `Mapa`/`Desocupado`/`Teleporte` = terreno). Card de terreno ou OCR incerto → não clica, fecha o card e devolve “não encontrado” para tentar o nível abaixo. Validado no ouro nv.1: recusa o card “Desocupado” e não envia marcha |
| A busca do **Ouro** não achava nó / ajustava o nível no lugar errado | O painel de busca acompanha o ícone do recurso selecionado: Comida fica em ~0,35w, Pedra ~0,65w e **Ouro ~0,80w**. No Ouro os controles reais são − em (881,418), + em (1162,418) e BUSCAR em (1023,487). Os detectores procuravam −/+ perto do centro (0,37w/0,63w) e rejeitavam BUSCAR acima de 0,72w; o template do “+” casava no “−” e o bot ajustava o nível em (600/881), não buscava e concluía “sem campo de Ouro”. Além disso, no começo de uma coleta longa a barra verde é só um sliver (7–11 px) e não era detectada — o Ouro ativo ficava “não identificado” | Corrigido: `_select_resource` guarda o x do ícone tocado; −/+ e BUSCAR são procurados em volta dele; o template `search_buscar` (0,99+ no painel real; ≤0,56 em cards/mapa) é aceito em qualquer posição; `is_search_panel_really_open` também usa o template global; a barra verde é detectada com limiar folgado (sliver) e a miniatura `assets/pt/troops_gold.png` foi capturada de uma coleta real (Ouro nv.3). Validado ao vivo: − (881,418) / + (1162,418), BUSCAR 0,994 em (1023,487) → REUNIR 0,801 → Novas tropas → Marchar 0,99 → **marcha enviada (Ouro nv.3)**; a lista mostrou `Coleta 01:48:xx` e o classificador leu **Ouro 1** |
| BUSCAR sem nó deixava o painel de busca aberto e o nível abaixo falhava com “mapa não confirmado” | Quando o jogo não acha campo no nível, o painel de busca continua aberto; o bot devolvia “não encontrado” sem fechá-lo, então a tentativa do nível seguinte não confirmava o mapa/HUD (visto no Ouro nv.2 → nv.1) | Corrigido: ao não fechar após o BUSCAR, o bot fecha o painel com o **back** do Android (sem clicar no topo/eventos) antes de tentar o nível abaixo. Validado: Ouro nv.2 sem nó → fechou → tentou nv.1 |
| Miniaturas do painel "Tropas" não reconhecidas na leidian1 (Pedra/Madeira/Comida) | As contas estão em **eras/temas diferentes**: leidian0 = "Idade do Aço" (nós azulados/verdes) e leidian1 = "Idade das Trevas" (nós tan/ruínas). O template da Pedra da leidian0 (azul-acinzentada) não casava com a Pedra tan da leidian1 (0,49); o mesmo vale para Madeira/Comida. Sem isso, a linha ativa virava "não identificada" e o bot não preenchia as vagas. Em 19:02 apareceu ainda uma **segunda arte da Madeira** no tema Trevas: a linha ficou com 0,671 contra `troops_wood_dark` (limiar 0,80) e o bot não enviou as filas | Corrigido: variantes por tema (`assets/pt/troops_stone_dark.png`, `troops_wood_dark.png`, `troops_wood_dark2.png`, `troops_food_dark.png`; o Ouro veio de uma coleta real da leidian1: `troops_gold.png`). A `troops_wood_dark2.png` foi extraída do frame real `logs/gather_list_debug.png` (19:02) e está coberta pelo teste `test_second_dark_wood_variant_is_recognized`. O classificador usa a variante de maior score por linha. Validado com painéis reais: leidian0 (Aço) → Comida/Madeira/Pedra; leidian1 (Trevas) → Pedra 0,984, Madeira 1,000, Ouro 0,978 (inclusive com barras-sliver) e, em 19:11, Comida/Madeira/Pedra com a nova variante. Se aparecer outro tema/era/arte, a linha fica "não identificada" (o bot não envia às cegas) e salva `logs/gather_list_debug.png` — mande o print que eu capturo a variante |
| "MARCHAR ainda disponível/desabilitado" e "nenhuma marcha enviada" mesmo com as marchas saindo | No emulador lento o painel de marcha não fechava em 6,5 s; o bot via o botão desabilitado depois do clique e concluía "sem tropas/marcha livre", cancelando as filas restantes e não contando o envio. Ao vivo na leidian1, Madeira e Pedra saíram (lista 3/3) e o log dizia "nenhuma marcha enviada" | Corrigido: botão desabilitado **depois** do clique agora é "não confirmado" (não cancela as demais); se nenhum envio foi confirmado, o bot relê a lista de Tropas e, havendo mais coletas ativas que no início, confirma o envio e encerra a rodada normalmente. "Sem tropas" de verdade continua sendo detectado **antes** do clique (MARCHAR desabilitado). Validado: 2 filas restantes (Madeira/Pedra) saíram, 3/3 ativas; a releitura confirmou |
| Painel de **Tropas** ficou aberto e as tarefas de cidade falharam com “vista unknown” (leidian1, 18:32) | O detector do cabeçalho do painel falhou (banner/tema/transição); o bot desistiu de ler a lista e **não fechou o painel**. Coleta cidade e Aliança não reconheceram a cidade e não rodaram; fechando o painel manualmente, o ciclo seguinte funcionou. Na mesma sessão o bot contou **9–11 coletas** numa conta com **3 vagas**: o detector de barras aceitava “pontinhos” verdes de 3×6 px da mesma linha como linhas extras (a barra cheia de 415 px + 3 pontinhos = 5 linhas) | Corrigido em três frentes: (1) se o painel abriu, o widget de marchas sumiu e o HUD do mapa está coberto, o bot considera o painel aberto **mesmo sem o cabeçalho** e lê a lista; (2) o painel é sempre fechado com back/X e verificado — e não reclicla o widget quando ele sumiu; (3) antes das tarefas de cidade, visão indefinida + overlay → back (`_close_unknown_overlay`). O detector de barras exige altura/área de barra real (~18 px) e **agrupa blobs pela mesma linha**: 2 marchas = 2 linhas. Validado ao vivo: `1 coleta ativa — Comida 1` → `1 de 3 fila(s) já ativa(s) — enviando só as 2 restante(s)` → Madeira enviada → Pedra T1 (o BUSCAR não fechou naquela tentativa; em 19:11 o nó nv.1 foi achado e a marcha saiu) → painel fechado |
| O bot clicava no **ícone de diagnóstico de rede** (topo-direita) em vez de "Toque para Iniciar" | O OCR não lê "Toque para Iniciar" (texto claro sobre cenas animadas). A preparação achava que já era cidade e o worker rodava as tarefas no login; a checagem de "marchas ativas" confundia o céu azul/ícone de rede com o widget de marchas (1180,143) e tocava ali | Corrigido: a tela de login é detectada por um **template visual** do texto (`assets/pt/login_start.png`, recorte real 1280x720; score 0.59–1.0 no login e ≤0.43 na cidade/loading) e o toque usa o ponto do próprio texto (~640,606). A preparação e o worker (a cada ciclo) tocam em "Toque para Iniciar" antes de qualquer tarefa. O widget de marchas agora exige forma/tamanho/posição do botão real (27×28 px, preenchimento ~0,97, perto de 1179,147) e só é tocado no mapa. Validado ao vivo: "Tela de login — toquei em 'Toque para Iniciar' (641,606)" → "Entrou no jogo" |
| No boot a frio o jogo ainda estava em "Carregando X%" e a coleta falhava | A barra de loading quase vazia (ex.: 11%) não era reconhecida pela visão | Corrigido: a preparação sequencial e o worker leem "Carregando/Loading" por OCR (sem confundir com o chat da cidade), esperam o jogo carregar e dão 7 s para estabilizar depois de abrir o emulador; o mapa também ganhou espera real de HUD (até 90 s) e o worker tem timeout de ADB de 20 s |
| As bolhas de recurso da cidade não são coletadas | O módulo **Coleta cidade** está desligado em **Bot → Central → Módulos** (ou a tela não é a cidade / está com painel aberto) | Ligue o módulo (novo padrão: ligado). Ele só age com a HUD da cidade (martelo/globo), lê as bolhas pelo ícone (cartão bege ou branco) e toca uma vez por tipo — no jogo, um toque coleta todas as bolhas do mesmo recurso. Se o jogo mudar os ícones numa atualização, substitua os arquivos `src/assets/pt/city_bubble_food.png`, `city_bubble_wood.png`, `city_bubble_stone.png`, `city_bubble_gold.png` (recortes do ícone com fundo transparente/máscara) |
| O bot não ajuda a aliança — ou tocava no menu azul em vez do aperto de mão | O detector antigo pegava **qualquer badge vermelho** no canto inferior direito (inclusive o “...”/“51” do menu azul) e ainda declarava sucesso sem verificar; o widget de ajuda só aparece quando há ajuda pendente | Corrigido: o bot reconhece o **aperto de mão** por template embutido (`src/assets/pt/alliance_help_button.png`), toca no centro do botão e confirma pelo toast “Você ajudou todos os membros.” (OCR) e/ou pelo desaparecimento do widget. Se o toque não registrar, repete uma vez; se não confirmar, avisa e **não** marca como enviada. O template `alliance_help` do usuário não é mais necessário. Se o ícone mudar numa atualização, substitua `alliance_help_button.png`. Sem ajuda pendente o módulo fica quieto (“condição ainda não pronta”) |
| "Pronto para rodar" dizia **Treino OK** sem campos marcados — ou dizia que faltavam campos na leidian0, que tem os 4 marcados | A prontidão/`module_requirements` usavam chaves erradas (`archery`/`stable`/`siege` em vez de `archery_range`/`siege_workshop`), procuravam `empty_click` em `building_points` (ele fica em `ui_points`) e aceitavam “templates completos” como suficientes, embora `TrainTask.can_run` exija ao menos 1 campo marcado | Corrigido: as três fontes (readiness, `module_requirements`, startup) usam as chaves reais e exigem **ao menos 1 campo marcado**; `empty_click` vem de `ui_points`; testes atualizados. Na leidian1, sem marcações, a prontidão mostra ✖ e o treino é desligado no início |
| **Pesquisa** fica em “condição ainda não pronta” mesmo com o template `research` capturado | `ResearchTask.can_run` exige o botão PESQUISAR **visível na cidade**, mas esse botão só aparece depois de abrir a Academia. O módulo está marcado **❌ Incompleto**; o fluxo (slots fixos, fallback azul) ainda não é seguro | Correção no plano (`docs/PLANO_MODULOS.md`, seção 3.10): `can_run` = Academia marcada + template existente; abrir a Academia; ler tecnologia/fila; negar gemas; confirmar. Até lá, não ligue Pesquisa em produção |
| Instância some da lista | `ldconsole` ainda inicializando | Clique **Atualizar status**; o bot também tenta `list2` e `list` e lê `vms/config` |
| Porta ADB diferente | Instância customizada | Use `adb_serial_overrides` no `config.json` |
| O bot fechou o LDPlayer e abriu outra instância sozinho | É o **modo sequencial** (padrão): uma instância por vez | Normal: ao final da rodada de cada farm o emulador é fechado; depois de todas, o bot espera a hibernação e recomeça. Para manter todos abertos, use `"sequential_instances": false` no `config.json` |
| No boot a frio o jogo ainda estava em "Carregando X%" e a coleta falhava | A barra de loading quase vazia (ex.: 11%) não era reconhecida pela visão | Corrigido: a preparação sequencial lê "Carregando/Loading" por OCR, espera o jogo carregar e dá 7 s para estabilizar depois de abrir o emulador; também aumentou a espera pela HUD do mapa/lupa |
| `Nenhuma instância LDPlayer` | Emulador fechado ou sem instância | Abra o LDPlayer 9 e crie uma instância |
| Templates não batem | Resolução diferente de 1280×720 | **Ajustar 1280×720** na GUI |
| `RoK não instalado` | Pacote ausente na instância | Instale pela Play Store do emulador |
| Bot não pausa no captcha | Sem template e OCR desligado | Instale o Tesseract ou capture `captcha` |
| Cliques deslocados | Escala DPI do Windows | A GUI já tenta `SetProcessDpiAwareness`; rode em 100% |

## Planos dos módulos (Construções e demais)

O **plano completo** — estado real, riscos, MVP, capturas necessárias, ordem do
ciclo, critérios de aceite e decisões pendentes — está em
**[docs/PLANO_MODULOS.md](docs/PLANO_MODULOS.md)**. Ele cobre todos os módulos:
Captcha, Pop-ups, Aliança, Coleta cidade, Treino, Hospital, Missões,
VIP/Taverna, Construções, Pesquisa, Escoteiros, Bárbaros e Coleta no mapa.

**Construções — MVP validado ao vivo (decisões do usuário):** só Prefeitura,
seguindo a **cadeia real de “Ir”** (o usuário autorizou seguir pré-requisitos
encadeados; nunca fillers), **sem gastar gemas nem speedups**, e **parando em
fila cheia/obra**. Na leidian1: Prefeitura 16→17 → “Ir” Hospital 15→16 →
“Ir” Quartel 10→11. O bot valida cada prédio pelo título, clica **só** em
“Aprimorar” (uma vez) e nunca em “Instantâneo/Acelerar/Comprar”. **Ao vivo
(29/12 ~11:26):** o Hospital já tinha terminado; o bot seguiu
Prefeitura → Hospital → **Quartel**, clicou **“Aprimorar” no Quartel** e a obra
**iniciou**: o timer **11:10:33** apareceu e os recursos caíram (comida
457,1K → 405,9K). Nenhuma gema/speedup foi clicada. A verificação de sucesso
daquela execução falhou porque o OCR do timer lia a ROI ampla; corrigi para
ancorar no **ícone verde** e ler o recorte à direita — o frame real agora lê
**11:10:33** (teste `test_timer_after_start_is_evidence`). Falta apenas rodar
um ciclo de sucesso depois dessa correção (o Quartel está em obra por ~11 h).
Antes, o Hospital 14→15 tinha sido iniciado manualmente para capturar estados.
Detalhes, riscos e capturas na seção 3.9 do plano.

**Estado atual no config:** a leidian1 está com a **Prefeitura marcada**
(ponto `0.40625, 0.30556`, no zoom do módulo) e **Nível da Prefeitura 16**; a
task **Construções fica desligada** (`tasks.upgrade=false`) — marque o card
na aba Central quando quiser usá-la. O **Hospital 14→15 terminou** e o
**Quartel 10→11 está em obra** (~11 h) desde o teste ao vivo. Ao rodar
Construções agora, o bot abre Prefeitura → “Ir” → Hospital → “Ir” → Quartel,
vê o Quartel sem seta verde e para sem clicar em acelerar/comprar; quando o
Quartel terminar, ele tenta o Hospital 15→16 (pode faltar recurso; nesse caso
para com segurança).

**Troca de personagens (29/12):** a **leidian0** ficou com
`switch_characters=true` (2 estrelas: `rksA001` e `RKS Murok 2`), `switch_wait_s`
**120** e `sequential_visit_timeout_switch_s` **1800**; a leidian1 ficou com a
troca **desligada**. O worker real (`--serve leidian0 --only
popups,city_collect --once`) percorreu as 2 estrelas, confirmou cada troca pelo
✓ verde, voltou para `rksA001` e encerrou; log em
`captures/personagens_worker_roleta_estrela_r12.log`. A descoberta/entradas
automáticas **não são salvas** no config (a lista é relida no jogo a cada
rodada); `characters` ainda tem só a entrada antiga. A coleta da cidade do
`rksA001`, que falhava por um falso positivo do `city_button`, foi corrigida
(limiar 0,90) e validada depois (5 → 0 bolhas). O módulo **Pop-ups** ainda pode
abrir “Reabastecer Recursos” quando um convite de aliança aparece e o `clear_ui`
procura X no topo; é um risco pré-existente do Pop-ups, não da troca.
