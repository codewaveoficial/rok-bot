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
| **Treino** | ✅ Pronto (calibrado na leidian0) | Fluxo completo: campo → vazio → campo, tier T1–T5, TREINAR com confirmação e retry; cooldown 180 s. **Usa o zoom da cidade por padrão** (`modules.train.use_zoom=true`) para achar os 4 campos em qualquer lugar; a vista é aplicada antes do treino. **Confere os 4 campos contra a referência da calibração** e, se não alinhar, abre o mapa, volta à cidade e reaplica o zoom (até 3 tentativas). Se os pontos herdados não servirem para o personagem (ex.: F2), **procura cada campo pela imagem** perto do ponto ou na cidade inteira, atualiza os pontos do ativo e revalida. A prontidão usa as chaves reais (`archery_range`/`siege_workshop`) e exige ao menos 1 campo marcado | Marcar os 4 campos + lugar vazio **na mesma vista do módulo** (com zoom, por padrão) + calibrar tiers. A leidian1 ainda está sem marcações |
| **Coletas (mapa)** | ✅ Pronto | **5 filas**, cada uma com **recurso + nível** (pode repetir o mesmo recurso, ex.: 3× Madeira). Cidade → mapa → lupa → recurso → zera o nível e sobe até o escolhido → BUSCAR → marcha; se não houver campo no nível, tenta os níveis abaixo. Antes de enviar, lê a lista **Tropas** e identifica o que já está coletando **por recurso** (barras verdes + miniaturas; "a caminho" pelo texto do alvo): envia **só as filas que faltam**; se todas as filas marcadas já estiverem ativas, volta à cidade e **hiberna** pelo tempo sorteado na faixa. **Recurso ainda bloqueado (ícone cinza no Search, ex.: Pedra/Ouro na conta nova) é pulado sem clicar**; se o modal **“Novas tropas”** disser “Nenhuma tropa para enviar em marcha”/“Unidades: 0/…”, o bot fecha com **back** e cancela as filas restantes | Filas marcadas na aba Coletas + templates |
| **Coleta na cidade** | ✅ Pronto | Na cidade, reconhece as bolhas de recurso (milho/comida, tora/madeira, pedra, moeda/ouro) pelo **ícone dentro do cartão** — funciona tanto com o cartão bege quanto com o branco (as bolhas pulsam) — e toca **uma vez por tipo**: no jogo, 1 toque coleta todas as bolhas daquele recurso (validado ao vivo: 3 comidas, 2 pedras, 2 madeiras e 2 ouros sumiram, um tipo por toque). Redetecta ao fim de cada passada, só repete para o que ficou e nunca clica onde a bolha já sumiu. Não confunde com setas de upgrade, treino ou balões de texto; só age com a HUD da cidade (martelo/globo) e fora da tela de login | Módulo **Coleta cidade** ligado (novo padrão: ligado; aparece em **Bot → Central → Módulos**). Não precisa capturar template |
| **Aliança (ajuda)** | ✅ Pronto | No canto inferior direito, quando há ajuda pendente, aparece a bolha branca com o **aperto de mão** (Ajuda da Aliança) e um badge vermelho. O bot reconhece o aperto de mão pelo ícone (template embutido — não confunde com o badge vermelho do menu azul), toca **uma vez** e o jogo **ajuda todos os membros de uma vez** (toast “Você ajudou todos os membros.”); o widget some. Confirma pelo toast e/ou pelo desaparecimento do botão. Se o toque for engolido, repete uma vez; se não confirmar, **não** declara sucesso. Não abre painel nem procura “Ajudar tudo” (nessa versão o toque já ajuda todos) | Módulo **Aliança** ligado (novo padrão: ligado) e a conta estar em uma aliança. Não precisa capturar template |
| **Pop-ups** | ✅ Pronto (sempre ativo) | Fecha X por **forma** (cinza/branco/dourado/vermelho), cor ou template; promo/loja só com **back** (validado ao vivo em “ESPECIAIS DA FORJA”); **não clica em X da barra de eventos/topo** (nem X vermelho/claro fora de painel) e **não clica em convite de aliança sem X confiável**; não mexe em treino/upgrade/Tropas; guarda de login; se o popup persistir, avisa e **não** declara sucesso; roda de novo antes do mapa | `close`; `confirm`/`claim` ajudam em recompensa |
| **Personagens estrela (troca automática)** | ✅ Pronto — **corrigido após teste do usuário** | No jogo: **avatar → Perfil → Configurações → Personagens**. Lê os cartões da seção **PERSONAGENS ESTRELA** (estrela dourada), ignora os normais. **Se o ativo já é estrela, começa por ele e não troca antes das tarefas**; se não é, troca para a primeira. Só avança para a próxima estrela depois de **todas as tarefas do ciclo serem avaliadas** e a tela voltar para cidade/mapa; se alguma ficar bloqueada (vista/pop-up/carregamento/exceção/coleta falha), repete no mesmo personagem (até 3×) e, se persistir, encerra sem trocar. Ao fim, **reativa a primeira da lista**, confirma o ✓ verde e encerra a instância. Cada troca exige o **✓ verde**; nunca clica em NÃO nem em personagem normal. Se não houver estrela/lista ilegível, não troca e segue com o ativo. **Nomes quase iguais (ex.: `... F1` e `... F2`) são cartões/personagens distintos**; a deduplicação só vale para o mesmo cartão reexibido após rolagem | Ligar **Configuração → Personagens estrela** + Tesseract. Não precisa marcar slot |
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
3. roda um ciclo da instância (ajuda → coleta cidade → módulos de cidade → coleta; o Treino fica no bloco com zoom, antes de Construções);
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
- **Treino** — **checkbox “Usar zoom da cidade no treino”** (ligado por padrão), marcar os 4 campos, lugar vazio, tier por prédio, calibrar ícones T1–T5. Ao mudar o zoom, remarcar campos + lugar vazio na mesma vista. A captura com zoom salva a referência usada para conferir a vista depois; se os marcadores já estiverem certos, basta abrir “Marcar campos de treino” e fechar. Se um personagem tiver os campos em outra posição (ex.: F2), o bot procura cada campo pela imagem e atualiza os pontos só daquele personagem nesta sessão
- **Construções** — marcar Prefeitura, Academia, Hospital, Taverna, Campo de escoteiros etc.
- **Coletas** — **5 filas de marcha**, cada uma com **recurso** (Comida/Madeira/Pedra/Ouro) e **nível** (1–12). Marque as filas que o bot deve enviar; pode repetir o mesmo recurso (ex.: 3× Madeira) — cada fila marcada envia 1 marcha. Antes de enviar, o bot confere a lista **Tropas** e envia só as filas que ainda não estão coletando. Recursos ainda não liberados (ícone cinza) são pulados; fila sem tropas fecha o modal “Novas tropas” e cancela as restantes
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
4. Aba **Treino**: deixe **“Usar zoom da cidade no treino”** ligado (padrão) e marque os 4 campos e um lugar vazio **na mesma vista com zoom** (o bot afasta a câmera antes de treinar)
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
4. **Módulos de cidade, sem zoom:** Hospital → Missões → VIP/Taverna
5. **Módulos de cidade com zoom:** **Treino** → Construções → Pesquisa
6. **Mapa:** Escoteiros → Bárbaros (se ligados)
7. **Coleta no mapa** (a última)

**Por que:** a ajuda é 1 toque e as bolhas podem sumir quando a cidade é
mexida. Hospital/Missões/VIP rodam na vista normal; **Treino, Construções e
Pesquisa usam zoom** e ficam juntos no fim da cidade para o bot não ficar
alternando a câmera. O Treino entrou no grupo de zoom para achar os 4 campos em
qualquer lugar da cidade (antes de Construções). Com os módulos ativos hoje
(Aliança, Coleta cidade, Treino, Construções e Coleta), a ordem prática continua
**Aliança → Coleta cidade → Treino → Construções → Coleta**. Escoteiros/Bárbaros
usam marchas e a coleta lê a lista Tropas; por isso vêm antes, com
orçamento/cooldown, e a coleta é sempre a última.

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
   digital do cartão para não duplicar ao rolar). **Cartões distintos na mesma
   página nunca são agrupados por semelhança de nome**; a deduplicação serve só
   para o mesmo cartão que reaparece depois da rolagem. Personagens normais
   (estrela cinza) nunca são clicados;
3. **se o ativo já for uma estrela, começa por ele — sem trocar antes das
   tarefas.** Se o ativo não for estrela (ou não estiver na lista lida), aí sim
   toca no cartão da primeira estrela → diálogo **“Entrar com este
   personagem?”** → **SIM** (botão ciano; o **NÃO** vermelho nunca é alvo) →
   espera o splash/login (“Toque para Iniciar”) e a cidade; o pop-up
   **INFO → CONFIRMAR** (ex.: muralha) é confirmado pelo texto;
4. relê a lista e exige o **✓ verde** no cartão do alvo para considerar a troca
   feita;
5. roda **todas as tarefas do ciclo** nesse personagem (módulos ativos, na
   ordem do ciclo, com a config dele);
6. só depois de o ciclo fechar **sem tarefa bloqueada** (vista/pop-up/
   carregamento/exceção) e a tela voltar para cidade/mapa, troca para a próxima
   estrela; ao terminar, **volta para a primeira da lista**, confirma o ✓ verde
   e encerra a instância. No modo sequencial o emulador fecha e o bot vai para a
   próxima.

**Ordem:** se o ativo é a 2ª estrela, a ordem fica `2ª → 1ª → … → volta à 1ª`;
se é a 1ª, fica `1ª → 2ª → … → volta à 1ª`. A “primeira” do retorno é sempre a
primeira da lista do jogo.

**Nomes quase iguais (conta nova):** se a lista mostra `[-FD-]fDKing F1` e
`[-FD-]fDKing F2`, são **dois personagens diferentes**. A deduplicação por
nome/hash vale apenas para o mesmo cartão reexibido após a rolagem — não para
dois cartões visíveis na mesma tela. O alvo, o ✓ verde e o personagem ativo
usam essa identidade; antes o F2 era colapsado no F1 e a leitura ficava
“2 cartões / 1 estrela”, então o bot não trocava. Um sufixo numérico curto
diferente (`F1`/`F2`, `Murok 2`/`Murok 3`) também é tratado como personagem
distinto; IDs longos (ex.: `Governador23444040`) continuam tolerando um dígito
perdido pelo OCR.

**Ciclo incompleto = não troca:** tarefa que não pôde nem ser avaliada (vista
da cidade indisponível, exceção, coleta que falhou sem ser “já coletando”),
ou tela final presa em carregamento/pop-up, **não** conta como ciclo concluído.
O bot registra o motivo, permanece no mesmo personagem e repete as tarefas
(`character_cycle_max_retries`, padrão **3**, com `character_retry_wait_s`,
padrão **4 s**). Se continuar incompleto após as tentativas, **encerra a rodada
sem trocar de personagem** — nunca troca no meio de um ciclo quebrado.

**Config por personagem:** se `characters` tiver uma entrada com o mesmo nome
(comparação tolerante a ruído de OCR), o bot usa o CH/pontos/filas/treino dessa
entrada; se não houver, cria uma entrada em memória herdando os padrões da
instância. A lista descoberta **não é gravada** no config automaticamente.
Estrelas fora da lista do jogo não entram na rotação.

**Quando não troca:** sem nenhuma estrela, ou se a contagem do cabeçalho não
fechar com os cartões lidos, o bot não troca e roda só o personagem ativo. Se a
troca não for confirmada, ele **não** roda tarefas no personagem incerto e
encerra a rodada; na próxima, relê a lista. Os campos antigos
`loops_per_character`/slots manuais não são mais usados.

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
  "modules": { "train": { "use_zoom": true }, "upgrade": { "use_zoom": true } }
}
```

Por instância (`leidian0`, …): pontos de prédios, campos de treino, `empty_click`,
personagens, filas de coleta. Para a troca automática: `switch_characters`
(ligado pelo checkbox da GUI), `switch_wait_s` (padrão **120 s**; o código usa
no mínimo 120 s para o carregamento do reino) e `characters` (entradas
opcionais por personagem, casadas pelo nome). `loops_per_character` e
`slot_index`/`tap_point` são legado e não são usados pela troca ESTRELA.
`character_cycle_max_retries` (padrão **3**) e `character_retry_wait_s`
(padrão **4** s) controlam as repetições quando alguma tarefa do ciclo fica
bloqueada.
O Treino usa `modules.train.use_zoom` (padrão **true**; a GUI tem o checkbox
“Usar zoom da cidade no treino”) e o lugar vazio em `ui_points.empty_click`.
Os 4 campos e o lugar vazio precisam ser marcados na mesma vista do módulo;
`Marcar campos de treino` e `Marcar lugar vazio` já capturam com o zoom do
Treino. A captura com zoom também grava `instances.<nome>.train_zoom_ref`
(recortes compactos dos 4 campos, ~1 KB) — é a referência para o bot conferir
a altura do zoom e reencontrar os campos pela imagem quando os pontos de um
personagem não batem. Se o zoom configurado mudar, a referência antiga é
ignorada; remarcar os campos cria uma nova. Os pontos relocalizados ficam na
entrada do personagem ativo **nesta sessão** (não são gravados no config).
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
| Treino não acha os campos / clica no lugar errado depois de mudar o zoom ou trocar de personagem | Pontos (campos ou `empty_click`) marcados na vista oposta à do módulo, Ctrl+wheel não deixou a cidade na mesma altura, ou o personagem tem os campos em posições diferentes (ex.: F2 herda os pontos do F1) | Use **Treino → Marcar campos de treino** e **Marcar lugar vazio** com o checkbox de zoom no mesmo estado. Com referência salva, o bot confere os 4 campos após o zoom; se não alinhar, **tenta reencontrá-los pela imagem** (perto do ponto e depois na cidade inteira), atualiza os pontos do personagem ativo e revalida. Se não localizar, abre o mapa, volta à cidade e reaplica (até 3×) e, se ainda falhar, não treina. Sem referência, renova a câmera pelo mapa antes de aplicar. Para ativar/renovar a referência, abra **Marcar campos de treino** com zoom (os marcadores precisam estar certos) |
| 2ª/3ª fila de coleta “buga”, não sai do painel ou não confirma a marcha | Sem tropa/vaga sobrando: o jogo abre **“Novas tropas”** com **“Nenhuma tropa para enviar em marcha”** e **“Unidades: 0/…”**, mas o botão MARCHAR continua laranja | Corrigido: o bot lê o texto do modal (OCR) antes de clicar em MARCHAR; com 0 unidades, cancela as filas restantes, fecha o painel com **back do Android** (e, se preciso, no X do cabeçalho confirmado pelo título “Novas tropas”), sem clicar na barra de eventos. Aumente as tropas/vagas ou reduza as filas. O `_open_search` também foi corrigido: se o painel não abrir, reclica a lupa (até 3 tentativas) e retorna falha em vez de clicar às cegas |
| Fila de Pedra/Ouro “buga” na coleta | O recurso ainda não está liberado na conta: o ícone fica **cinza** no Search e o toque não troca a aba (o painel continua em “Bárbaros”); o bot tentava nível/BUSCAR no painel errado | Corrigido: antes de clicar, o bot mede a cor/saturação do ícone do recurso. Ícone cinza (ex.: Pedra/Ouro na conta nova em Idade do Bronze) é **pulado com aviso**, a busca é fechada com back e as demais filas seguem. A verificação foi validada com frames reais (bloqueados ~59 de saturação; liberados ≥ 122) |
| Treino fica em IDLE com "condição ainda não pronta" | Falso positivo de overlay na cidade (`blue_panel` em tela escura/azulada ou convite de aliança detectado com botões azuis soltos) | Corrigido: `blue_panel` exige azul vivo; o convite de aliança exige os 2 botões colados e da mesma altura; o OCR não casa mais tokens de 1 letra com "prefeitura". Se continuar, rode `python -m src.cli --probe` e veja a linha `Tela:` |
| Cidade lida como mapa / Coleta cidade "vista da cidade indisponível" | O botão de **mapa** da cidade casava com o template `city_button` a ~0.825 (limiar antigo 0.80) | Corrigido: limiar do `city_button` subiu para **0.90** (mapa real ~0.997); a troca de personagens também não depende de `is_in_city` (toca o avatar direto). Rode `--probe` para conferir `Tela:` |
| Troca de personagens não abre a lista / fica voltando | OCR de "Personagens" falhou, layout de Configurações diferente por conta, ou a tela foi lida como Perfil (banner "Governador ...") | Corrigido: `looks_like_profile` exige "PERFIL" ou rótulos da barra do perfil; o bloco "Personagens" é procurado pelo rótulo em **toda a grade** (conta antiga: 2ª linha à esquerda; conta nova: 1ª linha à direita) — sem ponto fixo. A engrenagem ainda tem fallback visual (0.848,0.820). Veja `logs/troca_timeout_*.png` / `logs/personagem_alvo_*.png` |
| Lista mostra "2 cartões" mas o bot diz "li 1 estrela" / não troca para o segundo | Os dois ESTRELA da conta nova têm nomes quase iguais (`... F1` e `... F2`); a deduplicação por semelhança/hash colapsava o F2 no F1 | Corrigido: cartões diferentes da mesma página nunca são deduplicados; a deduplicação só vale entre páginas (rolagem). Sufixo numérico curto diferente = personagem diferente, no alvo/✓/ativo e na escolha do match de nome. Evidência do teste: `logs/personagens_estrela_20261229_165353.png` (2 estrelas; ativo F1) e log “seção ESTRELA tem 2 cartões; li 1 estrela” |
| Cliques estranhos no topo, “Reabastecer Recursos” ou “Centro de Alianças” durante o ciclo | `clear_ui` tocava X vermelho/branco da barra de eventos; o convite de aliança usava um X estimado mesmo sem X confiável | Corrigido: `clear_ui` valida `_close_point_allowed`/painel antes de X vermelho, X por forma e fallback; `find_invite_close` não devolve posição estimada; convite sem X não é overlay nem é clicado. A troca de personagens não usa `clear_ui` |
| Bot trocou de personagem com tarefas puladas / tela carregando | O worker considerava “ciclo completo” mesmo com Aliança/Coleta/Treino/Construções bloqueados e a tela presa | Corrigido: tarefas bloqueadas por vista/exceção/coleta falha e tela final inválida marcam ciclo incompleto; o bot repete no mesmo personagem (até 3×) e não troca se persistir |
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
task **Construções está ligada** (`tasks.upgrade=true`). O **Hospital 14→15 terminou** e o
**Quartel 10→11 está em obra** (~11 h) desde o teste ao vivo. Ao rodar
Construções agora, o bot abre Prefeitura → “Ir” → Hospital → “Ir” → Quartel,
vê o Quartel sem seta verde e para sem clicar em acelerar/comprar; quando o
Quartel terminar, ele tenta o Hospital 15→16 (pode faltar recurso; nesse caso
para com segurança).

**Troca de personagens (29/12):** a **leidian0** está com
`switch_characters=true` (na conta antiga validada, 2 estrelas: `rksA001` e
`RKS Murok 2`; na conta nova atual, `[-FD-]fDKing F1` e `F2`),
`switch_wait_s` **120** e `sequential_visit_timeout_switch_s` **1800**; a
leidian1 ficou com a troca **desligada**. A descoberta/entradas automáticas
**não são salvas** no config (a lista é relida no jogo a cada rodada);
`characters` ainda tem só a entrada antiga na conta nova. A coleta da cidade do
`rksA001`, que falhava por um falso positivo do `city_button`, foi corrigida
(limiar 0,90) e validada (5 → 0 bolhas).

**Correção após o teste do usuário (13h):** o log real mostrou dois problemas:
(1) o **Pop-ups** clicou no X claro do topo em `(1118,22)` e num X vermelho em
`(1003,69)`, abrindo “Reabastecer Recursos” e prendendo a tela em carregamento;
(2) o worker considerou “ciclo concluído” com Aliança/Coleta/Treino/Construções
pulados e trocou de personagem. Corrigido: `clear_ui` só clica em X com painel
(`_close_point_allowed`/`point_on_panel`), convite de aliança sem X confiável
não é clicado nem conta como overlay, e **ciclo incompleto não troca** — repete
no mesmo personagem (até 3×) e, se persistir, encerra sem trocar. Também mudou a
ordem: **a estrela que já está ativa roda primeiro, sem troca antes das
tarefas**; só depois de todas as tarefas avaliadas e da tela voltar para
cidade/mapa o bot avança. Validação ao vivo (13:21): ativo `RKS Murok 2`; o bot
não trocou antes, executou Aliança (sem ajuda pendente), Coleta cidade
(9 → 0 bolhas), Treino (4 campos), tentou Construções e enviou a Coleta no mapa
(3/3 marchas); **só então** trocou para `rksA001` (✓ conferido) e começou as
tarefas dele. O teste foi interrompido por mim após essa confirmação; o guarda
do X vermelho foi adicionado depois e está coberto por testes (o ciclo completo
dos dois personagens com o executável final não foi reexecutado). O run anterior
`--only popups,city_collect --once` segue como evidência de encerramento limpo
após as 2 estrelas: `captures/personagens_worker_roleta_estrela_r12.log`.

**Zoom no Treino e conta nova (29/12):** o Treino usa o **zoom da cidade por
padrão** (`modules.train.use_zoom=true`; checkbox “Usar zoom da cidade no
treino” na aba Treino). A task garante a cidade e aplica a vista do módulo antes
de procurar os 4 campos; “Marcar campos de treino” e “Marcar lugar vazio”
capturam na mesma vista do Treino. O Treino entrou no grupo de zoom, logo antes
de Construções — com os módulos ativos hoje a ordem prática continua
Aliança → Coleta cidade → Treino → Construções → Coleta. **Validado ao vivo
pelo usuário na conta nova (29/12 ~16:55):** o bot aplicou o zoom, achou os 4
campos recalibrados (Quartel, Campo de arqueiros, Estábulo, Oficina de cerco) e
iniciou o treino T1 nos quatro. A tela de Configurações da conta nova
(“Personagens” na 1ª linha à direita) abriu a lista; nela aparecem 2 ESTRELA
(`[-FD-]fDKing F1` ativo e `F2`) e 1 normal.

**Correção da troca na conta nova (29/12 ~17h):** o teste do usuário mostrou
“seção ESTRELA tem 2 cartões; li 1 estrela” — o F2 era deduplicado como se
fosse o mesmo cartão do F1 (nomes/hashes quase iguais). Corrigido: cartões
diferentes da mesma página nunca são deduplicados; a deduplicação só ocorre
entre páginas (rolagem); sufixo numérico curto diferente (`F1`/`F2`) identifica
personagem diferente no alvo, no ✓ verde, no ativo e no melhor match de nome.
Evidência/fixture: `tests/fixtures/character_list_f1_f2_l0.png`. Coberto por
testes de visão, descoberta, alvo e rotação. A leitura ao vivo já confirmou
**2 estrelas**; no teste das 18:24 a troca **F1 → F2** foi confirmada pelo ✓
às 18:40:46 e o F1 completou os 4 campos de treino. **Falta validar o ciclo
completo com o treino do F2 após a correção de localização dos campos.**

**Conferência do zoom e recuperação (29/12 ~17:45):** no ciclo das 17:40 o
log mostrou cliques nos pontos marcados sem abrir o menu do campo e fallbacks
em offsets; o usuário observou a cidade fora da altura calibrada. No ciclo das
17:49 (após reiniciar), o zoom alinhou e os 4 campos foram treinados. Para não
depender disso, foi implementada uma conferência:

- ao marcar os campos com zoom, a captura parte de uma câmera renovada
  (**mapa → cidade**) e o zoom é aplicado sobre ela; a tela de marcação salva
  `train_zoom_ref` (recortes 16×12 normalizados de cada campo, ~1 KB no total);
- no runtime, depois do Ctrl+wheel o bot compara os recortes atuais com a
  referência. Se pelo menos 2 dos 4 campos estiverem alinhados, o zoom é aceito;
- se não alinhar, loga “Zoom NÃO confere…” e tenta **reencontrar cada campo
  pela imagem** (`relocate_train_fields`, `src/vision/city_zoom.py`): procura
  o recorte de cada campo perto do ponto configurado (±140 px) e, se faltar
  algum, varre a área jogável da cidade. Exige todos os campos com pontuação
  ≥ 0,45 e em posições distintas. Achando, atualiza os pontos do personagem
  ativo (cópia efetiva e entrada em memória, sem sobrescrever os do F1) e
  revalida a vista;
- se não localizar os campos, **abre o mapa, volta à cidade e reaplica** o
  zoom (até 3 tentativas) e tenta a busca de novo. Se ainda falhar, salva um
  frame `logs/treino_campos_falhou_*.png` e **não treina com a vista errada**;
- sem referência, o bot renova a câmera pelo mapa antes de aplicar o zoom e
  avisa no log; para ativar/renovar a conferência, abra **Treino → Marcar campos
  de treino** com o zoom ligado e confira os marcadores (se estiverem certos,
  pode só fechar: a referência é salva).

Testes em `tests/test_city_zoom.py` (referência, overlay de treino, zoom/
deslocamento errado, reset e reaplicação, falha segura após 3 tentativas,
localização no F2, busca na cidade inteira e rejeição de tela que não é
cidade). **Validação ao vivo:** no teste do usuário (18:24–18:44), o F1 fez os
4 campos e a troca para o F2 foi confirmada; no F2 a conferência detectou
**0/4**, tentou o reset 3 vezes, não confirmou e **não treinou com a vista
errada** (como projetado). Na validação manual no F2 (29/12 ~19:05), após
reset + zoom, a busca local achou os campos em **Quartel (699,143), Arqueiros
(779,194), Estábulo (884,248) e Cerco (958,305)** — 4/4 alinhados — e o toque
no ponto do Quartel abriu o painel **Quartel Nível 2**. **Falta rodar o worker
completo no F2 com a localização automática** (o treino do F2 após a troca).
430 testes passaram e o GUI layout smoke tem 35 checks.

**Coleta: sem tropas e recurso bloqueado (29/12 ~19:35–19:55):** no teste do
usuário, a Fila 1 (Comida) saiu; a Fila 2 (Madeira) abriu **“Novas tropas”**
com **“Nenhuma tropa para enviar em marcha”**, **“Nenhuma unidade
selecionada”** e **“Unidades: 0/11.000”**, mas o botão MARCHAR continuava
laranja e o bot ficou tentando MARCHAR/“X painel marcha” sem conseguir sair.
Correções:

- **Sem tropas:** o bot lê o texto do modal por OCR (`no_troops_to_send`) antes
  de clicar em MARCHAR; com “Nenhuma tropa”/“Unidades: 0/…” ele **não clica**,
  cancela as filas restantes e fecha o modal. Se o primeiro clique passou, a
  checagem também ocorre antes de repetir o clique.
- **Fechar o modal:** o fechamento agora tenta primeiro o **back do Android**
  (não clica em HUD/eventos) e, se preciso, o **X do cabeçalho do “Novas
  tropas”**, confirmado pelo título via OCR e detectado na faixa superior
  direita (ou na coordenada do modal); o `clear_ui` fica como último recurso
  (30/12: o X genérico da barra de eventos deixou de ser clicado — ver a seção
  de 30/12). Se todas as filas foram puladas por falta de tropas, a task marca
  `skipped_reason="no_troops"` para o worker não repetir o ciclo como falha.
- **Recurso bloqueado:** no F2 em Idade do Bronze, **Pedra e Ouro estão
  cinzas** no Search; tocar em Pedra não muda a aba (o painel continua em
  “Bárbaros”). Antes de clicar, o bot mede saturação/pixels coloridos do ícone
  (`resource_icon_locked`). Ícone cinza → **não clica**, registra o bloqueio,
  fecha a busca com back, pula a fila e segue para as próximas. A conta antiga,
  com Pedra liberada, continua sendo aceita (ícone colorido).
- Se todas as filas forem puladas por bloqueio, a task marca
  `skipped_reason="resource_blocked"` e volta à cidade sem repetir a coleta à
  toa.

**Evidências:** frames reais `tests/fixtures/gather_no_troops_l0.png`
(“Novas tropas” sem unidades), `gather_search_locked_l0.png` /
`gather_search_wood_l0.png` (Pedra/Ouro cinzas no F2),
`gather_search_stone_unlocked_l1.png` (Pedra liberada na conta antiga) e
`gather_troops_available_l0.png` (painel com 2.570/12.500 unidades). No F2, o
back fechou o modal “Novas tropas” ao vivo; a detecção de “sem tropas” foi
validada no frame real do seu teste. **Falta rodar o worker completo depois
dessas travas** (a coleta com tropas disponíveis segue igual). Testes novos em
`tests/test_gather_guards.py`; 430 testes passaram e o GUI layout smoke tem 35
checks.

**Correções do run longo e validação ao vivo (30/12):** a revisão do run de
29/12 (20:25–22:03) está em `logs/evidencias_20261229/revisao_20261229.md`.
Correções aplicadas:

- **Recurso bloqueado (falso positivo da Madeira):** a cor passou a ser medida
  no **centro real do ícone** devolvido pelo template (`hit −20 px` no y), não
  na coordenada fixa de layout (~21 px à direita). Limiares novos: saturação
  < 70 **ou** pixels coloridos < 45% = bloqueado. Medido ao vivo na leidian1
  (30/12): Madeira saturação 128 / 81% (liberada); Pedra 36 / 17% e Ouro
  46 / 30% (cinzas, bloqueados de verdade). Depois do toque, o bot confere que
  o **BUSCAR acompanhou o ícone** (Madeira → BUSCAR em x=641 para ícone em
  638); se não acompanhar, não segue no painel errado.
- **Fechamento do “Novas tropas”:** o detector de painel agora exige sinal
  forte (estrutura do painel ou título/texto por OCR); o cinza/amarelo na
  âncora do MARCHAR não conta sozinho. Em várias capturas reais o detector
  antigo dava falso positivo (mapa, cidade, login, busca). O X do cabeçalho é
  guardado antes do back e o fechamento é confirmado com polling (~2 s); o X
  genérico da barra de eventos não é mais clicado. **Validado ao vivo** na
  leidian1 (30/12 12:14): modal real com 2.750/9.500 tropas → back → mapa; o
  detector antigo ainda dizia “painel aberto”, o novo aceitou o fechamento.
- **Marcha enviada:** `_await_march_sent` usa o mesmo sinal forte + HUD do
  mapa. O mapa real da leidian1 (que tem blob amarelo perto da âncora do
  MARCHAR) podia fazer o detector antigo dizer “painel aberto” e repetir o
  clique; agora confirma o envio no mapa.
- **Tutorial “Conselheiro” (BUSCAR sem card):** na leidian1, ao achar o
  primeiro ponto de recurso, o jogo cobre o card com um tutorial de 4 passos
  (seta “>” em ~1065,662); o card com REUNIR só aparece depois. O bot detecta
  “Conselheiro” por OCR no cabeçalho e avança a seta (até 8 toques) enquanto
  espera o card. **Validado ao vivo:** 4 toques → card “Nível 2 Campo
  Madeireiro” → REUNIR. Fixtures `gather_advisor_leidian1.png` e
  `gather_card_leidian1.png`.
- **HUD do mapa após a marcha:** `_ensure_on_map` exige a HUD real
  (lupa/castelo), espera até 3 s, tenta limpar overlay e só então reabre o
  mapa; entre filas tenta mais uma vez; se a lupa for recusada por HUD ausente,
  recupera o mapa e tenta de novo. Falhas salvam
  `reunir_debug_mapa_nao_confirmado.png`, `..._mapa_perdido_entre_filas.png`,
  `..._go_city_falhou.png` ou `..._search_nao_abriu.png`.
- **Treino (conferência/localização):** com a referência do zoom, a tentativa
  1 só aplica e confere; se falhar, **reseta mapa → cidade e reaplica** antes
  de localizar (a localização só roda da tentativa 2 em diante). A busca fica
  na área jogável (0,12–0,88 w × 0,16–0,82 h) e exige score individual
  ≥ 0,60, média ≥ 0,70, mínimo 2 campos e posições distintas; os pontos são
  revalidados numa captura nova. Campo sem confiança é **pulado**
  (`train_skip_fields` / `train_unconfirmed_fields`, por personagem em
  memória) em vez de clicar no ponto antigo; a pendência força novo
  reset+localização no ciclo seguinte. Pontos só são atualizados para campos
  confirmados. **Ainda falta validar o Treino ao vivo depois dessas mudanças.**
- **Painel de treino antes de TREINAR:** valida o painel, os tiers T1…T5 no
  layout esperado (T1 em 630,175; TREINAR em 989,590; tolerância ~70×43 px) e
  o botão TREINAR (template forte ≥ 0,80 ou centro no layout). O painel errado
  de 20:37 (T1 em 772,161 / TREINAR em 740,557) é abortado sem cliques
  (`treino_painel_layout_*.png`). T2 antigo com `train_confirm` 0,84 continua
  aceito pelo template.

**Evidências (30/12):** fixtures novos `gather_search_leidian1_live.png`,
`gather_search_leidian1_wood.png`, `gather_search_leidian1_stone.png`,
`gather_map_leidian1.png`, `gather_advisor_leidian1.png`,
`gather_card_leidian1.png`, `gather_troops_available_l1.png` e
`train_panel_archery_ok.png`; capturas ao vivo em `logs/r46_live_*.png`.
Testes: `tests/test_gather_guards.py` (25), `tests/test_train_panel.py` (7),
`tests/test_city_zoom.py` (24); **469 testes passaram** e o GUI layout smoke
tem 35 checks. Executável e release de 30/12 validados em pasta limpa.

**Construções — cadeia completa da Prefeitura (30/12):** no teste do usuário,
o bot abriu a Prefeitura (pede Muralha), foi para a Muralha (pede Taberna), foi
para a Taberna — e fechou/pulou. O log mostrou
`título do pré-requisito não reconhecido` no 3º painel. Causas e correções:

- **Nomes dos prédios:** o jogo mostra **“Taberna”** (com B) e **“Pedreira”**;
  o mapa `BUILDING_PT` só tinha `"taverna"` (com V) e não conhecia Pedreira,
  Fazenda, Madeireira nem Mina de Ouro. Todos os nomes da lista do usuário
  foram adicionados (Taberna/Taverna, Pedreira, Fazenda, Madeireira/Serraria,
  Mina de Ouro), além dos que já existiam. Validado ao vivo: o painel real
  “Aprimorar Taberna para o nível 6” (+ “Ir” para “Nível 6 Pedreira”) passou a
  ser reconhecido.
- **Lista completa por nível da Prefeitura:** a tabela fornecida pelo usuário
  (Lv.2–25, incluindo os pré-requisitos transitivos) virou
  `full_requirements` em `src/data/city_hall.json` e `full_requirements()` em
  `src/planner/city_hall.py`. O `UpgradeTask` loga a lista completa do alvo
  (ex.: CH 7 → quarry, tavern, wall, storehouse) e **valida cada prédio da
  cadeia** contra ela; se um “Ir” abrir um prédio fora da lista, para com
  `fail-closed` e salva `upgrade_fora_dos_requisitos_*.png` em vez de subir o
  prédio errado. A lista direta do planner continua sendo usada para o rush.
- **Nível da Prefeitura defasado no config:** a leidian1 estava configurada
  como **CH 16**, mas o jogo mostrava **Prefeitura nv.6 → 7**. O bot agora lê o
  alvo do painel e corrige o nível em memória (log “config diz CH 16, mas o
  painel mostra…”), recalculando as listas; o `config.json` da leidian1 foi
  corrigido para **6** (instância e personagem ContaTeste). A leidian0 segue
  com o valor configurado e será corrigida em memória quando o painel for
  legível (o campo é editável em Personagens).
- **Título ilegível/banner:** o título agora é lido primeiro numa faixa mais
  estreita (a ROI larga voltava vazia em capturas ao vivo) e o painel é
  esperado por ~10 s; banners de evento (“destruiu Bandeira”) podem cobrir o
  título por alguns segundos. Em falha, o log mostra o OCR bruto e salva
  `upgrade_titulo_nao_reconhecido_*.png` / `upgrade_painel_sem_titulo_*.png`.
- **Depois do “Ir”:** o bot aceita tanto o **painel do pré-requisito aberto
  direto** (sem seta verde, ex.: Taberna → Pedreira) quanto a **seta verde**
  (com polling de até 12 s); não clica às cegas e não confunde o painel antigo
  com ciclo.
- **Validação ao vivo (30/12):** num dry-run com o `UpgradeTask` real
  (bloqueando o toque em “Aprimorar”), o bot percorreu **Prefeitura 6→7 →
  Muralha 6 → Taberna 6**, reconheceu a Taberna e clicou em “Ir”; os painéis
  reais e a lista completa foram lidos. O passo seguinte (Pedreira) não foi
  confirmado ao vivo por causa de banner de evento/decoração no meio do teste;
  nenhuma obra foi iniciada. Testes novos em `tests/test_upgrade_flow.py`
  cobrem os nomes, a classificação Taberna/Pedreira, a tabela completa, o
  título ao vivo, a correção de config e o painel direto. Fixtures:
  `upgrade_cityhall_6to7_live.png`; capturas em `logs/r48_chain*.png` e
  `logs/evidencias_20261230/`.
