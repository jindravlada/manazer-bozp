# Manažer BOZP 4.4.0

Aktuální verze: 4.4.0

### 🎬 Videonávody a ukázky programu

Na oficiálním YouTube kanálu najdete představení Manažera BOZP, ukázky jednotlivých modulů, návody k jejich používání i přehledy novinek.

**▶️ [Navštívit YouTube kanál Manažer BOZP](https://www.youtube.com/@ManazerBOZP)**

## 📥 Stažení aplikace

Hotovou aplikaci není nutné sestavovat ze zdrojových kódů. Ke stažení je poslední zveřejněné vydání 4.3.1 z 15. 12. 2026. Balíčky verze 4.4.0 se teprve připravují. Před aktualizací vytvořte úplnou zálohu ve Správě dat a uložte ji mimo datový adresář aplikace.

### Linux

**Manažer BOZP 4.3.1 – AppImage**

[⬇️ Stáhnout Manažer BOZP pro Linux](https://github.com/jindravlada/manazer-bozp/releases/download/v4.3.1/Manazer-BOZP-4.3.1-x86_64.AppImage)

Po stažení nastavte soubor jako spustitelný a spusťte jej.

**Manažer BOZP 4.3.1 – AppImage pro starší Linux**

[⬇️ Stáhnout Manažer BOZP pro starší Linux](https://github.com/jindravlada/manazer-bozp/releases/download/v4.3.1/Manazer-BOZP-4.3.1-oldlinux-x86_64.AppImage)

Tento balíček je sestavený na Ubuntu 22.04 pro starší Linux. Po stažení ho rovněž nastavte jako spustitelný.

Připravované soubory verze 4.4.0:

- `Manazer-BOZP-4.4.0-x86_64.AppImage`
- `Manazer-BOZP-4.4.0-oldlinux-x86_64.AppImage`

AppImage verze 4.4.0 zatím není veřejně dostupný.

### Windows

**Poslední dostupná verze: Manažer BOZP 4.3.1 – instalační program**

Připravovaný soubor verze 4.4.0: `Manazer_BOZP_4_4_0_Setup.exe`.

Instalátor verze 4.4.0 zatím není dostupný.

[⬇️ Stáhnout Manažer BOZP pro Windows](https://github.com/jindravlada/manazer-bozp/releases/download/v4.3.1/Manazer_BOZP_4_3_1_Setup.exe)

Určeno pro Windows 10/11.

Kontrolní součty všech tří balíčků jsou v souboru `SHA256SUMS` u vydání.

[Všechna vydání a soubory ke stažení](https://github.com/jindravlada/manazer-bozp/releases)

## O aplikaci

Manažer BOZP je lokální desktopová aplikace pro podporu evidence a řízení agendy bezpečnosti a ochrany zdraví při práci.

Aplikace v současné verzi pokrývá zejména tyto oblasti:

- pracovní plochu a agendu,
- audity systémů řízení,
- prověrky BOZP,
- právní požadavky,
- knihu úrazů a vyšetřování mimořádných událostí,
- statistiky a přehledy,
- řízení rizik,
- úkoly,
- kontroly,
- koordinaci BOZP,
- státní dozor v rámci agendy,
- události a jejich šablony,
- smlouvy odborně způsobilé osoby,
- správu dat a nastavení.

Aplikace pracuje lokálně na počítači uživatele. Nepotřebuje serverový backend. Uživatelská data nejsou součástí tohoto repository.

Samotné používání aplikace nezajišťuje splnění právních povinností.

## Stav projektu

Jde o aktivně vyvíjený projekt. Současná veřejná verze je 4.3.1 z 15. 12. 2026.

## Spuštění ze zdrojových kódů – Linux

Ověřené vývojové prostředí používá Python 3.14.4. Projekt v repozitáři nestanovuje širší rozsah podporovaných verzí Pythonu.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

## Testy

Automatizované testy se spouštějí jen v izolaci Bubblewrapu. Nástroj `bwrap` musí být v systému; do aplikace se neinstaluje a v AppImage ani ve Windows sestavení se nepoužívá.

```bash
python -m tests
python -m tests tests.test_process_isolation_1
```

Pád kompletního běhu `python -m tests` v jednom procesu zůstává nevyřešený. Regresní sada se proto spouští po modulech. Každý modul má vlastní proces stejného izolovaného spouštěče, pořadí odpovídá `discover` a běh je sekvenční. Pád jednoho modulu se eviduje samostatně a neukončí ostatní. Selhání izolace zastaví celý běh. Návratový kód je 0 při úplném úspěchu, 1 když některý modul selže, zůstane přerušený nebo nedokončený a 2 když běh zastaví izolace nebo bezpečné ukončení. Modul, ve kterém unittest nespustí žádný test, se nepočítá jako úspěšně otestovaný a je v souhrnu uveden samostatně.

Časový limit jednoho modulu je 300 sekund. Jiný kladný počet sekund se nastaví proměnnou `MANAZER_BOZP_MODULE_TIMEOUT`. Po překročení limitu řadič ukončí jen tento modul a jeho potomky, smaže jeho pracovní adresář a pokračuje dalším modulem. Takový modul je v souhrnu nedokončený. Když proces nelze bezpečně ukončit nebo jeho adresář bezpečně smazat, celý běh se zastaví.

```bash
python -m tests.regression_runner
python -m tests.regression_runner tests.test_process_isolation_1
```

Každý běh má vlastní pracovní adresář v `.test-tmp`, případně v adresáři z `MANAZER_BOZP_TEST_TMP`. Po skončení procesu se smaže jen tento adresář. Když se izolace nepodaří, testy se nespustí.

Pytest se spouští stejným vstupem, například `python -m tests pytest tests/test_backup_1a_format_metadata.py`. Přepínače pytestu se z příkazové řádky nepřebírají.

Nepodporované je přímé `python -m unittest`, přímé `python -m pytest` i spuštění jednotlivého souboru testu. Takové spuštění se odmítne dřív, než se otevřou uživatelská data, a stejně se odmítne i nové `python -m unittest` nebo `python -m pytest` spuštěné z podprocesu. Podproces, který zůstane ve stejné schránce, smí otevřít jen izolované úložiště. Test, který si dál přesměruje vlastní dočasný domov, z něj může dál číst a zapisovat. Vlastní zapisovatelný adresář bere z `writable_test_directory`. Projektový strom, včetně `.test-tmp` na původní cestě, zůstává ve schránce jen pro čtení.

Na Windows tato izolace procesu není, a testy se tam proto nespouštějí. Běžné ukládání dat aplikace se na Linuxu ani na Windows nemění.

## Vytvoření AppImage

Do stejného virtuálního prostředí doinstalujte nástroje pro sestavení a spusťte build:

```bash
python -m pip install -r requirements-build.txt
./build_release.sh
```

Skript si v případě potřeby stáhne oficiální linuxdeploy a před použitím ověří jeho SHA-256. Výsledkem je soubor `ManagerBOZP.AppImage`.

## Windows

Sestavení na Windows předpokládá:

- Python a lokální virtuální prostředí `.venv`,
- závislosti z `requirements.txt`,
- nástroje z `requirements-build.txt`,
- Inno Setup 6.

Sestavení se spouští skriptem `build_windows.bat`. Skript hledá `ISCC.exe` na `PATH` nebo v běžném umístění Inno Setup 6.

Instalátor 4.3.1 byl na Windows sestaven a prakticky ověřen. Instalátor 4.4.0 se zatím nesestavoval. Automatizované testy se na Windows nespouštějí. Poslední aplikační commit verze 4.4.0 je `ece247e`.

Dne 23. 12. 2026 doběhla kompletní modulová regrese pracovního stromu po doplnění úplnosti historické evidence, ještě před commity `ae2232b` a `ece247e`. Z 980 modulů bylo 979 úspěšných a 1 neúspěšný. Testů uspělo 8 591, neuspěl 1 a 8 jich bylo přeskočeno. Neúspěšný byl test veřejné dokumentace. Očekávání testu se následně opravilo a modul `tests.test_public_license_docs` prošel cíleně, 4 testy ze 4. Tato kompletní regrese se po commitu `ece247e` znovu nespouštěla.

Po commitu `ece247e` doběhla 23. 12. 2026 závěrečná cílená regrese 22 modulů vázaných na poslední statistické změny: 197 úspěšných testů z 197, bez pádů. Praktické ověření demonstrační databáze bylo úspěšně dokončeno. Pád jednoprocesového `python -m tests` zůstává nevyřešený.

Při obnově zálohy, která obsahuje dlouhé cesty, může obnova ve Windows selhat, pokud je `LongPathsEnabled` nastaveno na 0. Ověřené dočasné řešení je zapnout dlouhé cesty a Windows restartovat. Postup s oprávněním správce:

1. Otevřete Příkazový řádek jako správce.
2. Spusťte `reg add "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" /v LongPathsEnabled /t REG_DWORD /d 1 /f`.
3. Restartujte Windows.
4. Obnovu stejné zálohy zopakujte.

Systémové řešení, které nebude vyžadovat změnu registru, je plánováno do verze 4.4.1.

## Data

Provozní databáze, přílohy a zálohy vznikají až při používání aplikace a nejsou součástí zdrojového repository.

## Licence

Copyright © 2026 Ing. Vladimír Jindra

Manažer BOZP je svobodný software distribuovaný podle podmínek GNU General Public License, version 3 or any later version (GPL-3.0-or-later).

Úplné znění licence je v souboru [LICENSE.txt](LICENSE.txt).

Informace o hlavních externích komponentách jsou v souboru [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Licence těchto komponent nejsou licencí Manažera BOZP.

## Použité technologie

- Python
- PySide6 / Qt
- SQLAlchemy
- requests
- Pillow
- openpyxl
- PyInstaller
- linuxdeploy

## AI

Při vývoji byly využívány nástroje umělé inteligence, zejména ChatGPT a Cursor AI, jako pomoc při návrhu, programování, testování a dokumentaci. Autorem a držitelem copyrightu projektu je Ing. Vladimír Jindra.
