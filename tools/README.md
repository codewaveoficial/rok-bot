# tools/ — utilitários de desenvolvimento

Não são necessários para usar o bot; servem para diagnosticar e testar ao vivo.

| Arquivo | Para que serve |
|---|---|
| `live_test.py` | Roda o worker de UMA instância com módulos escolhidos, por N segundos, sem alterar o `config.json` (acelera delays para teste). Ex.: `python tools/live_test.py --instance leidian0 --tasks popups,train,gather --seconds 120` (adicione `--dump-stack` para capturar a stack se travar; `--hibernate 1` testa a hibernação com 1 min sem mexer no config; `--wake-test 12 --tasks popups --seconds 45` arma uma hibernação de 12 s no worker real e confirma o despertar) |
| `ocr_screen.py` | OCR de um PNG qualquer: `python tools/ocr_screen.py captura.png` |
| `inspect_screen.py` | Captura a tela da instância 127.0.0.1:5555 e mostra OCR + melhores scores dos templates de treino |
| `bench_match.py` | Mede o tempo de `_has_builder_hammer` / `_has_castle_button` / `view_kind` em capturas (performance da visão) |
| `gui_smoke.py` | Abre a GUI, navega nas etapas, exercita "Ativar recomendados" e salva screenshots — não inicia o bot |
| `gui_gather_smoke.py` | Testa a aba **Coletas** (recursos, níveis, hibernação e persistência) usando uma **cópia temporária** do config |
| `gui_bot_layout_smoke.py` | Garante que as abas do Bot, o campo de hibernação e os cartões de módulo ficam **dentro da janela** (regressão do layout cortado); usa cópia temporária do config |
| `gui_bot_screenshots.py` | Abre o app e salva prints em estado estável das abas (Central, Treino, Construções, Coletas, Configuração) em `captures/` |
| `gui_capture.py` | Helper de captura da janela via PrintWindow (funciona mesmo com os emuladores abertos cobrindo o app); usado pelos smokes/prints |
| `gui_sequential_smoke.py` | Teste ao vivo do **modo sequencial** pela GUI: com as instâncias fechadas, abre o LDPlayer, entra no jogo, roda uma rodada, fecha e passa para a próxima; confere que o config real não muda (demora alguns minutos) |
| `live_prepare_instance.py` | Testa só a preparação sequencial de UMA instância: abre o LDPlayer (se fechado), abre o RoK (`am start`), toca em "Toque para Iniciar" se aparecer, espera cidade/mapa e fecha. Ex.: `python tools/live_prepare_instance.py --instance leidian1` |
| `run_exe_cli.py` | Roda o `RoKBot.exe` congelado em modo CLI capturando a saída em tempo real (ex.: `python tools/run_exe_cli.py --run-all --max-seconds 300 --timeout 420`); valida o executável final e o modo sequencial |
| `make_icon.py` | Regenera `src/assets/icon.ico` / `icon.png` (ícone do app) |
| `make_release.py` | Depois do build, gera `release/RoKBot_v1.1_win64.zip` (exe + guia rápido + README + licença + config de exemplo) para enviar a amigos/clientes |

Para rodar/testar multi-instância em processos: `python -m src.cli --run-all` (veja o README).
