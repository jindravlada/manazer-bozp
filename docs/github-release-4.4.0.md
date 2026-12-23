# Manažer BOZP 4.4.0

Verze 4.4.0 navazuje na veřejné vydání 4.3.1. Toto je návrh poznámek k připravovanému vydání. Veřejné vydání zatím neproběhlo.

Před aktualizací vytvořte úplnou zálohu ve Správě dat a uložte ji mimo datový adresář aplikace. Při prvním spuštění 4.4.0 se před změnou databáze vytvoří další záloha a zkontroluje se její integrita. Když se zálohu nepodaří vytvořit nebo ověřit, migrace se nespustí a původní databáze zůstane beze změny. Vlastní záloha předem je přesto potřeba.

Pro instalaci stačí stáhnout a spustit příslušný instalační balíček pro váš operační systém. Soubor SHA256SUMS slouží pouze k volitelnému ověření integrity stažených souborů a není pro instalaci ani používání programu potřeba.

### Balíčky

Připravované názvy souborů:

- Linux: `Manazer-BOZP-4.4.0-x86_64.AppImage`
- Starší Linux, sestavení na Ubuntu 22.04: `Manazer-BOZP-4.4.0-oldlinux-x86_64.AppImage`
- Windows 10/11: `Manazer_BOZP_4_4_0_Setup.exe`

Veřejné balíčky verze 4.4.0 zatím nejsou dostupné. Ke stažení zůstává vydání 4.3.1.

Kontrolní součty budou v souboru `SHA256SUMS` přiloženém k vydání.

### 🎬 Videonávody a ukázky programu

Na oficiálním YouTube kanálu najdete představení Manažera BOZP, ukázky jednotlivých modulů, návody k jejich používání i přehledy novinek.

**▶️ [Navštívit YouTube kanál Manažer BOZP](https://www.youtube.com/@ManazerBOZP)**

## Novinky

Změny od veřejné verze 4.3.1.

Statistiky a přehledy

- Nový modul počítá ukazatele pracovní úrazovosti z živé evidence i z importované historie, včetně relativních ukazatelů, dnů pracovní neschopnosti, hospitalizace a následků úrazu.
- Historická data se importují z připraveného balíčku. U historického úrazu lze doplnit nepovinný čas a místo vzniku. Chybějící údaj se nedopočítává jako nula. Neúplný odstup od posledního úrazu se ukáže jako nejvýše známá hodnota. Historická DPN bez délky zůstane u hranice nad 3 dny známým minimem, pokud je tento údaj potvrzený.
- Úplnost historické evidence se potvrzuje výslovně. Import ani kontrola kvality potvrzení nevytvářejí. Nepotvrzené období bez evidovaného úrazu zůstane nedostupné. Potvrzený celý měsíc bez úrazu se vyhodnotí jako nula. Částečné potvrzení nulu nevytvoří. Potvrzení nenahrazuje chybějící statistické vstupy.
- Metodické informace statistických ukazatelů vycházejí ze skutečných parametrů zvoleného profilu.
- Analýzy umožňují členění, kombinace, Paretův diagram a časové pohledy podle měsíce, dne v týdnu, hodiny úrazu, doby od začátku směny, meziročního porovnání a klouzavých 12 dokončených měsíců. Paretův diagram používá zkrácené popisky kategorií. Úplný název zůstává v tabulce. Export analýzy obsahuje sloupec Kód, který zkrácený popisek mapuje na kategorii.
- Samostatně se vyhodnocuje vyšetřování a opatření, nemoci související s prací, struktura zaměstnanců a kvalita dat.
- Výstupy lze exportovat do ODT, XLSX, CSV a PNG. Export je anonymní.

Kniha úrazů

- Evidence vede opakovaná období pracovní neschopnosti, hospitalizace, statistické následky a datum úmrtí.
- Záznam o úrazu lze aktualizovat. Aktualizace mají vlastní povinnosti, příjemce, termíny, přílohy a historii.
- Druh úrazu se kontroluje upozorněním, které uložení nezastaví. Statistické CZ-ISCO se ukládá z druhu vykonávané práce v záznamu úrazu.
- Podklady k nemocenskému se evidují po souvislých úsecích pracovní neschopnosti. Povinnosti ČSSZ a ÚSSZ se signalizují podle jejich odeslání.

Pracovní plocha a zaměstnanci

- Panely pracovní plochy lze skrýt a uspořádat.
- Evidence zaměstnanců vede datum nástupu, datum narození, pohlaví a CZ-ISCO.

Ochrana dat při aktualizaci

- Přechod z veřejné verze 4.3.1 vytvoří před změnou databáze ověřenou předmigrační zálohu.
- Hlavní přechod se dokončí až po úspěchu všech dílčích migrací startu. Opakované spuštění hotovou zálohu nepřepíše.

## Ověření a omezení

- Poslední aplikační commit verze 4.4.0 je `ece247e`.
- 23. 12. 2026 doběhla kompletní modulová regrese pracovního stromu po doplnění úplnosti historické evidence, ještě před commity `ae2232b` a `ece247e`. Z 980 modulů bylo 979 úspěšných a 1 neúspěšný. Žádný modul nezůstal přerušený, nedokončený ani nespouštěný. Testů uspělo 8 591, neuspěl 1 a 8 jich bylo přeskočeno. Neúspěšný byl test veřejné dokumentace `tests.test_public_license_docs`. Očekávání testu se následně opravilo a modul prošel cíleně, 4 testy ze 4. Tato kompletní regrese se po commitu `ece247e` znovu nespouštěla.
- Po commitu `ece247e` doběhla 23. 12. 2026 závěrečná cílená regrese 22 modulů vázaných na poslední statistické změny. Úspěšných testů bylo 197 z 197, bez pádů. Otisk provozní a demonstrační databáze se před během a po něm shodoval.
- Praktické ověření demonstrační databáze bylo úspěšně dokončeno.
- Na izolované kopii databáze veřejné verze 4.3.1 vznikla před změnou schématu záloha `pre-migration-4.3.1-to-4.4.0`. Prošla kontrolou integrity se stavem použitelná s varováním a zachovala historický záznam i přílohu. Varování se týká jen chybějícího souboru nastavení, ne databáze ani příloh. Opakované spuštění hotovou zálohu nepřepsalo.
- Statistické grafy a exporty ODT, XLSX, CSV a PNG prošly cílenými testy. Zdrojový strom obsahuje 30 šablon ODT včetně `StatistickaZprava.odt`.
- Veřejné AppImage a Windows instalátor verze 4.4.0 se v této etapě nesestavují. Dřívější interní AppImage není balíčkem připravovaného vydání.
- Při obnově zálohy, která obsahuje dlouhé cesty, může obnova ve Windows selhat, pokud je `LongPathsEnabled` nastaveno na 0. Ověřené dočasné řešení je nastavit `LongPathsEnabled` na 1 a Windows restartovat. Postup s oprávněním správce: otevřít Příkazový řádek jako správce, spustit `reg add "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" /v LongPathsEnabled /t REG_DWORD /d 1 /f` a restartovat Windows. Poté obnovu stejné zálohy zopakovat. Systémové řešení je plánováno do verze 4.4.1.
- Pád kompletního běhu `python -m tests` v jednom procesu zůstává nevyřešený. Regrese se proto spouští po modulech.
