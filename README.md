# RoK Bot — BlueStacks

Aplicação Windows para automatizar cliques no **Rise of Kingdoms** dentro do BlueStacks, via ADB + reconhecimento de imagem (OpenCV). Não injeta memória no jogo e **não resolve captcha**: se aparecer verificação, aquela instância pausa.

Automatizar RoK quebra o ToS da Lilith. Use por sua conta e risco.

## O que já está pronto

- Descoberta automática das instâncias do BlueStacks 5 (`bluestacks.conf`)
- Multi-instância (um worker por emulador)
- **Multi-personagem por instância**: vários reinos no mesmo login; o bot cicla avatar → gerenciar personagens → slot
- Idioma do jogo selecionável: **pt** ou **en**
- GUI: start/stop, tarefas, planner, calibração, personagens, **captura de templates**
- Layout relativo 1280×720 como fallback (funciona mesmo sem todos os PNGs)
- Motor de visão + fluxos multi-passo para upar conta:
  popups, coleta, upgrade, pesquisa, treino, cura, quests, VIP/tavern, aliança, scout, gather, bárbaros, troca de personagem
- Captcha: detecta template e espera você resolver na mão

## Setup do BlueStacks (obrigatório)

1. Settings → Advanced → **Android Debug Bridge** ligado
2. Display **paisagem 1280×720** (ou 1600×900), DPI **240**
3. RoK em **inglês ou português**, o mesmo idioma escolhido na GUI
4. Conta **já fora do tutorial**
5. Uma janela do jogo aberta por instância

As instâncias atuais deste PC estão em **540×960 retrato**. Templates não vão bater bem nisso. Mude a resolução antes de farmar de verdade.

## Como rodar

```bat
install.bat
run.bat
```

Ou:

```bat
python -m pip install -r requirements.txt
python main.py
```

Teste só o ADB:

```bat
python -m src.cli --list
python -m src.cli --screenshot
```

## Primeiro uso

1. Abra o BlueStacks com o RoK na cidade
2. `Testar ADB` — tem que aparecer `online=True` e um screenshot
3. `Capturar tela` — PNG em `captures/`
4. Recorte os botões e salve em `src/assets/pt/` ou `src/assets/en/` com os nomes de `src/assets/manifest.json`
5. `Calibrar prédio` — clique em City Hall, Academy, Barracks, Wall, etc.
6. Informe o City Hall atual no planner
7. `Personagens` — cadastre os reinos da mesma conta (ex.: 4 farms), ligue a troca automática e calibre o slot na lista
8. Marque as instâncias e `Iniciar`

### Troca de personagem (vários reinos no mesmo login)

No RoK, um login Google/Lilith pode ter vários personagens em reinos diferentes. O bot faz:

1. Loop de tarefas no personagem ativo (`loops_per_character`, padrão 8)
2. Avatar → Gerenciar personagens → clique no slot → Entrar
3. Espera o load e passa para o próximo da lista

Templates úteis: `governor_avatar`, `character_manage`, `character_enter`.  
Se o slot não for encontrado por índice, use **Calibrar slot** na janela Personagens (com a lista aberta no jogo).

Sem templates PNG o bot conecta e gira o loop, mas quase não clica. A calibração + recortes são o “cérebro” visual.

## Arquitetura

`ADB (HD-Adb.exe) → screenshot → OpenCV → scheduler de tarefas → tap`

Cada instância roda num thread. Prioridade: verificação → popups → cura → coleta → upgrade/pesquisa/treino → rotinas da cidade → mapa.

## Não faz (de propósito)

- Tutorial inicial
- Resolver captcha com serviço pago
- Injeção no processo / bypass de anti-cheat
- KvK, rallies e eventos complexos (ainda)
