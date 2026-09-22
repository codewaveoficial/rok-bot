# RoK Bot — LDPlayer

Bot Windows para **Rise of Kingdoms** no **LDPlayer 9**, via ADB + visão (OpenCV / OCR).  
Não injeta memória no jogo e **não resolve captcha**: se aparecer verificação, a instância pausa.

Automatizar RoK quebra o ToS da Lilith. Use por sua conta e risco.

---

## O que o sistema faz hoje

| Módulo | Status | Onde | Zoom cidade |
|--------|--------|------|-------------|
| **Treino** | Pronto (foco atual) | Cidade | **Desligado** |
| Pop-ups | Pronto | Sempre | — |
| Construções (upgrade) | Pronto (marcar prédios) | Cidade | Ligado |
| Coletas no mapa | Pronto (filas) | Mapa | — |
| Hospital, missões, VIP/taverna, aliança, pesquisa, escoteiros | Código existe | Cidade/mapa | Conforme módulo |
| Paz / bárbaros | Placeholder na GUI | — | — |

**Treino** (fluxo real):
1. Abre a cidade **sem zoom**
2. Clica nos campos marcados (quartel, arqueiros, estábulo, cerco)
3. Se o menu radial mostra `>>` (já treinando) → pula
4. Senão clica no **hex de treino** (template `train_menu_*` ou detecção/offset)
5. No painel TREINAMENTO, clica **TREINAR**  
   - Cerco: sempre força **T1** antes de TREINAR
6. Desmarca o prédio num **lugar vazio** (grama) para não acertar a taberna/HUD

Também há: multi-instância LDPlayer, idioma do jogo **pt/en**, console ao vivo, captura de templates e calibração de pontos na tela.

---

## Requisitos

- Windows 10/11
- [LDPlayer 9](https://www.ldplayer.net/)
- Python 3.10+ (testado com 3.12+)
- [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) (OCR de botões; opcional se só usar templates)
- RoK instalado na instância, **fora do tutorial**

---

## Setup do LDPlayer (obrigatório)

1. Crie/abra a instância (ex.: `Farm_1`)
2. Resolução **paisagem 1280×720**, DPI **240**
3. ADB ativo (o bot usa `C:\LDPlayer\LDPlayer9\adb.exe` por padrão)
4. RoK em **português** ou **inglês** — o mesmo idioma da GUI (`game_language`)
5. Janela do jogo aberta e visível

Na GUI: **Ajustar 1280×720** tenta alinhar a janela ao ADB.  
Se a resolução estiver errada, os templates não batem.

---

## Instalação e execução

```bat
install.bat
run.bat
```

Ou:

```bat
python -m pip install -r requirements.txt
python main.py
```

Na primeira execução o bot cria `config.json` a partir dos defaults (caminho do LDPlayer, tarefas, etc.).

Teste só o ADB:

```bat
python -m src.cli --list
python -m src.cli --screenshot
```

---

## Interface (assistente em 3 passos)

### 1. Instâncias
- Detecta emuladores LDPlayer (`leidian0`, `leidian1`, …)
- Mostra online/offline, resolução e meta de farms
- Selecione a conta/farm que vai usar

### 2. Jogo
- Checagem se o RoK está instalado/aberto na instância

### 3. Bot
Fluxo sugerido na própria tela:

1. Selecione a farm  
2. Marque o treino  
3. Ative o módulo **Treino**  
4. **Iniciar**

**Controles:** Iniciar / Parar · Testar ADB · Ajustar 1280×720 · Capturar template · Limpar marcas  

**Abas:**

| Aba | Uso |
|-----|-----|
| **Treino** | Marcar os 4 campos + lugar vazio; status das marcas |
| **Construções** | Nível da Prefeitura + marcar prédios (módulo com zoom) |
| **Coletas** | Filas de coleta no mapa (recurso + nível) |
| **Paz** | Em breve |

Console ao vivo à direita: cada tap, status e erro.

---

## Treino — primeiro uso (recomendado)

Com o RoK na **cidade, sem zoom**, na mesma vista que o bot vai usar:

1. **Marcar campos de treino** — clique no quartel, arqueiros, estábulo e oficina de cerco  
2. **Marcar lugar vazio** — um ponto de grama livre (desmarcar prédio sem acertar HUD/taberna)  
3. **Capturar template** (se ainda não tiver):
   - Hex flutuante de treino de cada prédio → `train_menu_barracks`, `archery`, `stable`, `siege`  
     (recorte **só do hex** ~100–130px, não o prédio inteiro)
   - Botão azul **TREINAR** no painel → `train_confirm`  
   - Opcional: **ACELERAR** → `train_speedup`  
   - HUD: `city_button`, `map_button`
4. Ative o módulo **Treino** e **Iniciar**

Arquivos em `src/assets/pt/` (ou `en/`). Guia rápido: `src/assets/pt/LEIA-ME.txt`.

### Dicas de treino
- Marque e rode **sem zoom** (módulo Treino usa `use_zoom: false`)
- Se o cerco fica baixo na tela, o hex pode aparecer mais para baixo — o bot aceita match perto do prédio
- Cerco sempre seleciona **T1** antes de TREINAR
- Campos com ícone `>>` no menu radial são pulados (já treinando)

---

## Templates

Lista oficial: `src/assets/manifest.json`

| Nome | Conteúdo |
|------|----------|
| `city_button` / `map_button` | Botões Cidade / Mapa |
| `train_menu_*` | Hex de treino do menu do prédio |
| `train_confirm` | Só a palavra TREINAR (sem timer) |
| `train_speedup` | ACELERAR |

Sem PNGs o bot ainda conecta e usa pontos marcados + layout 1280×720, mas o menu de treino fica bem menos confiável.

---

## Configuração

Arquivo gerado: `config.json` (não versionado). Exemplo legado: `config.example.json`.

Principais chaves:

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
  "tasks": { "train": true, "popups": true },
  "modules": { "train": { "use_zoom": false } }
}
```

Por instância (`leidian0`, …): pontos de prédios, campos de treino, `empty_click`, personagens, filas de coleta.

---

## Arquitetura

```
LDPlayer (ADB) → screenshot RGB → OpenCV / OCR → tarefas → tap (Win32 ou ADB)
```

Cada instância roda num worker (thread). Prioridade aproximada: pop-ups → hospital → coleta cidade → upgrade/pesquisa/treino → rotinas → mapa.

---

## Não faz (de propósito)

- Tutorial inicial
- Resolver captcha com serviço pago
- Injeção no processo / bypass de anti-cheat
- KvK, rallies e eventos complexos
- Aba Paz / bárbaros (ainda placeholder na GUI)

---

## Estrutura do projeto

```
main.py / run.bat     → sobe a GUI
src/adb/              → LDPlayer, ADB, input
src/gui/              → CustomTkinter (assistente + módulos)
src/tasks/            → popups, train, gather, upgrade, …
src/vision/           → matcher, train_ui, OCR
src/assets/pt|en/     → templates PNG
logs/                 → console.log (ignorado no git)
```
