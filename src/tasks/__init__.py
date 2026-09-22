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

# Ordem = prioridade (captcha/popups primeiro; mapa por último).
TASKS = [
    CaptchaWatchTask(),
    PopupTask(),
    HealTask(),
    CityCollectTask(),
    UpgradeTask(),
    ResearchTask(),
    TrainTask(),
    QuestsTask(),
    VipTavernTask(),
    AllianceTask(),
    ScoutTask(),
    GatherTask(),
    BarbariansTask(),
]
