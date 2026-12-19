from moduly.kniha_urazu.services.ciselnik_service import kniha_urazu_ciselnik_service
from moduly.nastaveni.modely.responsibility_role import ResponsibilityRole
from moduly.nastaveni.repository.responsibility_role_repository import ResponsibilityRoleRepository

_CZ_ISCO_NEZMENENO = object()


class ResponsibilityRoleService:
    def __init__(self):
        self.repository = ResponsibilityRoleRepository()

    def get_all(self, include_inactive: bool = False) -> list[ResponsibilityRole]:
        return self.repository.get_all(include_inactive=include_inactive)

    def get_by_id(self, role_id: int | None) -> ResponsibilityRole | None:
        if not role_id:
            return None
        return self.repository.get_by_id(role_id)

    def create_role(
        self,
        *,
        name: str,
        description: str = "",
        active: bool = True,
        cz_isco: object = "",
        cz_isco_kod: object = None,
        cz_isco_nazev: object = None,
    ) -> ResponsibilityRole:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("Název role je povinný.")

        kod, nazev = self._cz_isco_pair(
            cz_isco=cz_isco,
            cz_isco_kod=cz_isco_kod,
            cz_isco_nazev=cz_isco_nazev,
        )
        role = ResponsibilityRole(
            name=normalized_name,
            description=description.strip(),
            active=active,
            cz_isco_kod=kod,
            cz_isco_nazev=nazev,
        )
        return self.repository.add(role)

    def update_role(
        self,
        role_id: int,
        *,
        name: str,
        description: str = "",
        active: bool = True,
        cz_isco: object = _CZ_ISCO_NEZMENENO,
        cz_isco_kod: object = _CZ_ISCO_NEZMENENO,
        cz_isco_nazev: object = _CZ_ISCO_NEZMENENO,
    ) -> ResponsibilityRole | None:
        role = self.repository.get_by_id(role_id)
        if role is None:
            return None

        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("Název role je povinný.")

        role.name = normalized_name
        role.description = description.strip()
        role.active = active
        if (
            cz_isco is not _CZ_ISCO_NEZMENENO
            or cz_isco_kod is not _CZ_ISCO_NEZMENENO
            or cz_isco_nazev is not _CZ_ISCO_NEZMENENO
        ):
            role.cz_isco_kod, role.cz_isco_nazev = self._cz_isco_pair(
                cz_isco="" if cz_isco is _CZ_ISCO_NEZMENENO else cz_isco,
                cz_isco_kod=None if cz_isco_kod is _CZ_ISCO_NEZMENENO else cz_isco_kod,
                cz_isco_nazev=None if cz_isco_nazev is _CZ_ISCO_NEZMENENO else cz_isco_nazev,
                display_pritomen=cz_isco is not _CZ_ISCO_NEZMENENO,
                kod_pritomen=cz_isco_kod is not _CZ_ISCO_NEZMENENO,
                nazev_pritomen=cz_isco_nazev is not _CZ_ISCO_NEZMENENO,
            )
        return self.repository.update(role)

    def activate(self, role_id: int) -> bool:
        return self.repository.activate(role_id)

    def deactivate(self, role_id: int) -> bool:
        return self.repository.deactivate(role_id)

    def display_name(self, role_id: int | None) -> str:
        role = self.get_by_id(role_id)
        return role.name if role else ""

    def cz_isco_z_roli(self, role_ids: list[int] | tuple[int, ...] | None) -> list[dict[str, str]]:
        """Jedinečná CZ-ISCO přiřazených funkcí, v pořadí prvního výskytu."""
        nalezena: list[dict[str, str]] = []
        videne: set[str] = set()
        for role_id in role_ids or ():
            role = self.get_by_id(int(role_id))
            if role is None:
                continue
            kod = (role.cz_isco_kod or "").strip()
            if not kod or kod in videne:
                continue
            videne.add(kod)
            display = kniha_urazu_ciselnik_service.sestav_cz_isco_display(
                kod,
                role.cz_isco_nazev,
            )
            nalezena.append(
                {
                    "kod": kod,
                    "nazev": (role.cz_isco_nazev or "").strip(),
                    "display": display or role.cz_isco_display,
                }
            )
        return nalezena

    def _cz_isco_pair(
        self,
        *,
        cz_isco: object,
        cz_isco_kod: object,
        cz_isco_nazev: object,
        display_pritomen: bool = True,
        kod_pritomen: bool = True,
        nazev_pritomen: bool = True,
    ) -> tuple[str | None, str | None]:
        data: dict = {}
        if display_pritomen:
            data["cz_isco"] = cz_isco
        if kod_pritomen:
            data["cz_isco_kod"] = cz_isco_kod
        if nazev_pritomen:
            data["cz_isco_nazev"] = cz_isco_nazev
        kniha_urazu_ciselnik_service.normalizuj_volitelne_cz_isco(data)
        return data.get("cz_isco_kod"), data.get("cz_isco_nazev")


responsibility_role_service = ResponsibilityRoleService()
