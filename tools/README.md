# tools/ — utilitários de desenvolvimento

Não são necessários para usar o bot; servem para diagnosticar e testar ao vivo.

| Arquivo | Para que serve |
|---|---|
| `live_test.py` | Roda o worker de UMA instância com módulos escolhidos, por N segundos, sem alterar o `config.json` (acelera delays para teste). Ex.: `python tools/live_test.py --instance leidian0 --tasks popups,train,gather --seconds 120` (adicione `--dump-stack` para capturar a stack se travar) |
| `ocr_screen.py` | OCR de um PNG qualquer: `python tools/ocr_screen.py captura.png` |
| `inspect_screen.py` | Captura a tela da instância 127.0.0.1:5555 e mostra OCR + melhores scores dos templates de treino |
| `bench_match.py` | Mede o tempo de `_has_builder_hammer` / `_has_castle_button` / `view_kind` em capturas (performance da visão) |
| `gui_smoke.py` | Abre a GUI, navega nas etapas, exercita "Ativar recomendados" e salva screenshots — não inicia o bot |
| `make_icon.py` | Regenera `src/assets/icon.ico` / `icon.png` (ícone do app) |

Para rodar/testar multi-instância em processos: `python -m src.cli --run-all` (veja o README).
