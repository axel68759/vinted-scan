"""Régulateur du débit : accélère tant qu'il y a du retard, s'arrête sur blocages répétés.

Le plancher de l'intervalle de chaque proxy (`interval_min_s`) bouge entre `base_floor`
(VSCAN_PROXY_INTERVAL_MIN_S, le rythme sage) et `hard_floor` (VSCAN_BOOST_MIN_INTERVAL_S, la
limite dure) : il baisse d'un cran par tick tant qu'il y a du retard, remonte sinon. Le débit
réel reste borné par la demande du planificateur et par l'AIMD de chaque proxy.

Un proxy est « bloqué » quand il est entré `threshold` fois de suite en cooldown sur refus
429/403 sans aucune réponse OK entre-temps (une rafale de requêtes en vol ne compte qu'une fois).
Il n'y a pas de fenêtre de temps : le cooldown double à chaque échec, une fenêtre fixe finirait
par ne plus rien voir. Il y a blocage quand au moins la moitié des proxies sont bloqués (un seul
proxy en difficulté parmi des proxies sains ne fait pas escalader). Escalade :
- niveau 0 : le rattrapage des anciennes annonces compte comme du retard ;
- niveau 1 : il ne compte plus (seules les nouveautés font accélérer) ;
- niveau 2 : le scraper s'arrête (plus aucune requête) jusqu'à intervention d'Axel.
Chaque escalade remet le plancher au rythme sage, et les refus des `grace_s` secondes qui suivent
(requêtes déjà en vol) ne comptent pas pour l'escalade suivante.
"""

from __future__ import annotations

HALTED = 2


class ScrapingHalted(Exception):
    """Le régulateur a arrêté le scraping (blocages répétés) : plus aucune requête ne part."""


class RateGovernor:
    def __init__(
        self,
        *,
        base_floor: float,
        hard_floor: float,
        step: float = 0.1,
        threshold: int = 3,
        grace_s: float = 60.0,
        level: int = 0,
        proxies: int = 1,
    ) -> None:
        if not 0 < hard_floor <= base_floor:
            raise ValueError("il faut 0 < plancher dur <= plancher de base")
        self.base_floor = base_floor
        self.hard_floor = hard_floor
        self.step = step
        self.threshold = threshold
        self.grace_s = grace_s
        self.level = min(level, HALTED)
        self.floor = base_floor
        self.min_distinct = max(1, -(-proxies // 2))  # moitié des proxies, arrondie au-dessus
        self._streaks: dict[str, int] = {}  # entrées en cooldown depuis le dernier OK
        self._ignore_until = float("-inf")

    @property
    def halted(self) -> bool:
        return self.level >= HALTED

    def record_refusal(self, now: float, proxy: str = "") -> None:
        """Un proxy vient d'entrer en cooldown sur refus 429/403."""
        if now >= self._ignore_until:
            self._streaks[proxy] = self._streaks.get(proxy, 0) + 1

    def record_success(self, proxy: str = "") -> None:
        """Une réponse OK : ce proxy n'est plus bloqué."""
        self._streaks.pop(proxy, None)

    def _blocked(self) -> bool:
        blocked = sum(1 for n in self._streaks.values() if n >= self.threshold)
        return blocked >= self.min_distinct

    def tick(self, now: float, *, late_feeds: bool, late_backfill: bool) -> bool:
        """Met à jour le niveau et le plancher. Rend True si le niveau vient de changer."""
        if not self.halted and self._blocked():
            self.level += 1
            self._streaks.clear()
            self._ignore_until = now + self.grace_s
            self.floor = self.base_floor
            return True
        if self.halted:
            return False
        backlog = late_feeds or (self.level == 0 and late_backfill)
        if backlog:
            self.floor = max(self.hard_floor, self.floor * (1 - self.step))
        else:
            self.floor = min(self.base_floor, self.floor * (1 + self.step))
        return False
