# Manažer BOZP 4.3.0

Verze 4.3.0 navazuje na veřejné vydání 4.2.1. Datum vydání je 8. 12. 2026.

Před aktualizací vytvořte zálohu ve Správě dat a uložte ji mimo datový adresář aplikace. Při prvním spuštění 4.3.0 se před změnou databáze vytvoří další záloha a zkontroluje se její integrita. Když se zálohu nepodaří vytvořit nebo ověřit, migrace se nespustí a původní databáze zůstane beze změny. Vlastní záloha předem je přesto potřeba.

### Balíčky

- Linux: `Manazer-BOZP-4.3.0-x86_64.AppImage`
- Starší Linux, sestaveno na Ubuntu 22.04: `Manazer-BOZP-4.3.0-oldlinux-x86_64.AppImage`
- Windows 10/11: `Manazer_BOZP_4_3_0_Setup.exe`

Kontrolní součty jsou v souboru `SHA256SUMS` přiloženém k vydání.

### 🎬 Videonávody a ukázky programu

Na oficiálním YouTube kanálu najdete představení Manažera BOZP, ukázky jednotlivých modulů, návody k jejich používání i přehledy novinek.

**▶️ [Navštívit YouTube kanál Manažer BOZP](https://www.youtube.com/@ManazerBOZP)**

## Novinky

Změny od veřejné verze 4.2.1.

Prověrky BOZP

- Dokončená a rozpracovaná prověrka má neměnný snímek metodiky. Pozdější úprava katalogu otázek historický výsledek nemění.
- Naplánovaná prověrka snímek nemá a rozsah oblastí se volí před zahájením.
- Aktualizace neslučuje distribuční vzor do uživatelského katalogu otázek.
- Plánované datum a předpokládaný konec jsou samostatné. Historický záznam se nedoplňuje o vymyšlený den.
- Naplánovaná prověrka se ukáže v Agendě, v Nadcházejících a v kalendáři. Prošlý nezahájený plán je v Připomínkách a nezvedne počet položek Po termínu.

Editor znalostí

- Lze spravovat oblasti a podoblasti, přesouvat, kopírovat a hromadně importovat otázky a zadat požadovaný objektivní důkaz.
- Aktivní oblasti jsou nad neaktivními. Uložené pořadí uvnitř skupiny se nemění.

Audity a prověrky

- Přehled vypořádání ukáže u otevřeného úkolu termín a odpovědnou osobu, u vypořádaného zjištění datum splnění.
- Celkové hodnocení zprávy je souvislý text. Počty od jedné do devíti jsou ve větách slovy. Oblasti se vypisují uloženým názvem.
- Text neoznačuje výsledek za systémové selhání. Doporučení není navazující úkol a zrušený úkol není splněné opatření.
- Nehodnocené body a body, které nešlo posoudit, se nevydávají za vyhovující výsledek.
- Nevztahuje se se nepočítá do jmenovatele hodnocení a v roční statistice je vykázané samostatně.

Smlouvy OZO

- Smlouvu lze ukončit. Ukončená smlouva zmizí z pracovní plochy, sjednaná platnost se neposouvá a historie končí datem ukončení.

Koordinace BOZP

- Seznam po otevření ukazuje aktivní koordinace. Koordinace po skončení platnosti je Ukončená.

Novinky BOZP

- Přehledy jsou v Agendě a na kartě pracovní plochy.
- Příprava přehledu je automatická. Zveřejnění je také automatické a může se zpozdit. Hodina dostupnosti nového přehledu není zaručená.
- Automatické stahování v aplikaci je volitelné a od pondělí 9:00 času Europe/Prague jen ověřuje, zda už je přehled zveřejněný. Tento čas není časem zveřejnění. Neúspěšný pokus se opakuje a ruční kontrola zůstává.
- Stahují se jen nové ověřené přehledy. Neúspěšné načtení ponechá poslední platný stav.

Pracovní plocha

- Datum v liště se kontroluje každou minutu a při návratu do aplikace. Při změně data se obnoví jen zobrazený modul.
- Neuložený formulář, dialog, elektronická zkouška a delší operace obnovení odloží.

Kniha úrazů

- Nový úraz má předvolený vrchní dozor OIP. Uložený údaj staršího úrazu se nemění.
- Ukazatel Šetření počítá úrazy s otevřeným vyšetřováním ve stavu Probíhá nebo Odloženo.
- Závěrečná zpráva úrazu nepřebírá nepotvrzené hypotézy z vyšetřování jako příčiny.

Vyšetřování mimořádných událostí

- Vyšetřování lze uzavřít a znovu otevřít. Neúplné uzavření nic nezapíše.
- Zpráva z vyšetřování používá jen uložené údaje. Kontrola spisu úkon doporučí, sama ho nezaloží.

Úkoly

- Nedokončený úkol bez vazeb lze smazat. Dokončený úkol, úkol čekající na kontrolu a úkol s vazbou smazat nejdou. Zrušení úkolu ho ponechá.

Právní požadavky

- Znění ze seznamu lze převzít až po otevření detailu změny.

Ochrana databáze

- Před změnou databáze na 4.3.0 se vytvoří záloha a ověří se její integrita. Neúspěch migraci zastaví.
- Už uložený snímek prověrky, výsledky a uživatelský katalog otázek se nepřepisují.
- Windows balíček obsahuje databázi časových pásem pro Europe/Prague.

## Ověření a omezení

- 7. 12. 2026 doběhla modulová regrese všech 861 modulů. Žádný modul nezůstal přerušený, nedokončený ani nespouštěný. Úspěšných modulů bylo 856 a neúspěšných 5. Testů uspělo 7547, neuspělo 7 a 12 jich bylo přeskočeno. Otisk uživatelské databáze se před během a po něm shodoval.
- Tři neúspěšné testy převádějí export do PDF a zůstávají neověřené. LibreOffice ze Snapu se nespustil s hlášením „timeout waiting for snap system profiles to get updated“. Jde o `test_eight_findings_fit_one_a4_page` a `test_unsettled_task_line_keeps_due_date_and_responsible_person` v `tests.test_prehled_vyporadani_export_4a` a o `test_report_matches_audit_task_line_and_completion_date` v `tests.test_prehled_vyporadani_proverky_1`.
- Zbývající čtyři neúspěchy téhož běhu byly textové kontroly celkového hodnocení proti staršímu očekávanému znění. Po 7. 12. se tyto a další dílčí změny ověřovaly jen následnými cílenými testy. Modulová regrese se znovu nespouštěla.
- Pád kompletního běhu `python -m tests` v jednom procesu zůstává nevyřešený. Regrese se proto spouští po modulech.
- Windows instalátor byl sestaven, aplikace se spustila a vytvoření zálohy vrátilo integritu databáze v pořádku. Automatizované testy se na Windows nespouštějí.
- Europe/Prague bez systémové databáze zón, včetně přechodu 29. 3. 2026 a 25. 10. 2026, byla cíleně ověřená na Linuxu. V nainstalované Windows aplikaci se přechod znovu nezkoušel.
- Běžný a starší linuxový AppImage jsou ze 7. 12. 2026. Windows instalátor je z 8. 12. 2026 a navíc obsahuje databázi časových pásem. Aplikační kód plánování Novinek se mezi balíčky neliší.
- Starší AppImage nebyl v této přípravě znovu spuštěn na cílovém starším systému.
