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
- Analýzy umožňují členění, kombinace, Paretův diagram a časové pohledy podle měsíce, dne v týdnu, hodiny úrazu, doby od začátku směny, meziročního porovnání a klouzavých 12 dokončených měsíců.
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

- Vývoj verze 4.4.0 je uzavřený na commitu `f1ec8ac`.
- 22. 12. 2026 doběhla kompletní modulová regrese všech 978 modulů. Úspěšných modulů bylo 978, neúspěšných 0 a přerušených 0. Testů uspělo 8564, neuspělo 0 a 8 jich bylo přeskočeno. Otisk provozní databáze se před během a po něm shodoval.
- Na izolované kopii databáze veřejné verze 4.3.1 vznikla před změnou schématu záloha `pre-migration-4.3.1-to-4.4.0`. Prošla kontrolou integrity se stavem použitelná s varováním a zachovala historický záznam i přílohu. Varování se týká jen chybějícího souboru nastavení, ne databáze ani příloh. Opakované spuštění hotovou zálohu nepřepsalo.
- Statistické grafy a exporty ODT, XLSX, CSV a PNG prošly cílenými testy. Zdrojový strom obsahuje 30 šablon ODT včetně `StatistickaZprava.odt`.
- Veřejné AppImage a Windows instalátor verze 4.4.0 se v této etapě nesestavují. Dřívější interní AppImage není balíčkem připravovaného vydání.
- Pád kompletního běhu `python -m tests` v jednom procesu zůstává nevyřešený. Regrese se proto spouští po modulech.
