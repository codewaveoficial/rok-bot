from src.tasks.alliance import AllianceTask
from src.tasks.barbarians import BarbariansTask
from src.tasks.city_collect import CityCollectTask
from src.tasks.gather import GatherTask
from src.tasks.heal import HealTask
from src.tasks.popups import CaptchaWatchTask, PopupTask
from src.tasks.quests import QuestsTask
from src.tasks.research import ResearchTask
from src.tasks.scout import ScoutTask
from src.tasks.train import TrainTask
from src.tasks.upgrade import UpgradeTask
from src.tasks.vip_tavern import VipTavernTask

# Ordem do ciclo (fonte única: src/engine/sequence.py):
# captcha/popups (segurança) → ajuda → coleta cidade → treino → demais módulos
# (hospital, missões, VIP/taverna e, por último, os que usam zoom: construções
# e pesquisa) → mapa (escoteiros → bárbaros) → coleta.
# A coleta é o último módulo: no modo sequencial, ao terminá-la a instância é
# finalizada e o bot passa para a próxima.
TASKS = [
    CaptchaWatchTask(),
    PopupTask(),
    AllianceTask(),
    CityCollectTask(),
    TrainTask(),
    HealTask(),
    QuestsTask(),
    VipTavernTask(),
    UpgradeTask(),
    ResearchTask(),
    ScoutTask(),
    BarbariansTask(),
    GatherTask(),
]
