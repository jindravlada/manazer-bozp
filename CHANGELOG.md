# Manažer BOZP

## Motto projektu

> Manažer BOZP není pouze software pro evidenci.
>
> Jeho cílem je pomáhat odborně způsobilým osobám řídit systém bezpečnosti a ochrany zdraví při práci, prokazovat plnění právních požadavků, podporovat prevenci rizik a vytvářet podklady pro neustálé zlepšování systému řízení BOZP.
>
> Projekt vzniká jako otevřený nástroj postavený na praktických zkušenostech z výkonu prevence rizik a interních auditů.

---

# Historie verzí

---

# Verze 4.4.0

Datum vydání:

Připravuje se.

Změny od veřejné verze 4.3.1.

Statistiky a přehledy

- Nový modul Statistiky a přehledy počítá ukazatele pracovní úrazovosti z živé evidence i z importované historie. Součástí jsou relativní ukazatele, dny DPN, LTIFR, LTISR, hospitalizace a následky úrazu.
- Lze nastavit metodiku, roční cíle a statistické profily. Historická data se importují z připraveného balíčku a opakovaný import stejné období nepřepisuje bez kontroly. U historického úrazu lze doplnit nepovinný čas a místo vzniku. Analýzy člení i podle charakteristiky pracoviště.
- Chybějící historický údaj se nedopočítává jako nula. Neúplný odstup od posledního úrazu se ukáže jako nejvýše známá hodnota. Historická DPN bez délky zůstane u hranice nad 3 dny známým minimem, pokud je tento údaj potvrzený.
- Úplnost historické evidence se potvrzuje výslovně. Import ani kontrola kvality potvrzení nevytvářejí. Nepotvrzené období bez evidovaného úrazu zůstane nedostupné. Potvrzený celý měsíc bez úrazu se vyhodnotí jako nula. Částečné potvrzení nulu nevytvoří. Potvrzení nenahrazuje chybějící statistické vstupy ani neúplné údaje jednotlivých úrazů.
- Metodické informace statistických ukazatelů vycházejí ze skutečných parametrů zvoleného profilu. U dnů DPN uvádějí započtení dne vzniku úrazu, strop délky, metodu A nebo B a rozsah započítávaných DPN.
- Analýzy úrazovosti umožňují členění, kombinace a Paretův diagram. Paretův diagram používá zkrácené popisky kategorií. Úplný název zůstává v tabulce. Export analýzy obsahuje sloupec Kód, který zkrácený popisek mapuje na kategorii. Časové analýzy zahrnují měsíc, měsíc v roce, den v týdnu, hodinu úrazu, dobu od začátku směny, meziroční porovnání a klouzavých 12 dokončených měsíců.
- Samostatné záložky vyhodnocují vyšetřování a opatření, nemoci související s prací, strukturu zaměstnanců a kvalitu dat.
- Statistické výstupy lze exportovat do ODT, XLSX, CSV a PNG. Export je anonymní a neobsahuje nastavení.

Kniha úrazů

- Evidence pracovního úrazu vede opakovaná období DPN, hospitalizace, statistické následky a datum úmrtí. Výpis o pracovním úrazu tato období uvádí.
- Záznam o úrazu lze aktualizovat. Aktualizace mají vlastní povinnosti, příjemce, termíny, přílohy a historii. Splněné povinnosti se v běžném zobrazení skrývají a zůstávají dohledatelné.
- Druh úrazu se kontroluje neblokujícím upozorněním. Druh Bez pracovní neschopnosti zůstává samostatnou kategorií i při později zapsané DPN a neshoda se signalizuje k ověření.
- Statistický údaj CZ-ISCO se ukládá z druhu vykonávané práce v záznamu úrazu. Pozdější změna CZ-ISCO u zaměstnance už zapsaný úraz nemění.
- Podklady k nemocenskému se evidují po souvislých úsecích DPN. Povinnosti ČSSZ a ÚSSZ se signalizují podle odeslání těchto podkladů. Mimořádné lékařské prohlídky mají sjednocenou signalizaci i při opakované DPN.
- Administrativní uzavírání pracovního úrazu bylo z Knihy úrazů odstraněno. Vyšetřování mimořádné události zůstává.

Pracovní plocha a zaměstnanci

- Panely pracovní plochy lze skrýt a uspořádat. Nevyřízené povinnosti pracovních úrazů mají samostatný panel.
- Evidence zaměstnanců vede datum nástupu, datum narození, pohlaví a CZ-ISCO. Kniha úrazů tyto údaje při výběru zaměstnance předvyplní.

Ochrana dat při aktualizaci

- Přechod z veřejné verze 4.3.1 na 4.4.0 vytvoří před změnou databáze ověřenou předmigrační zálohu. Když se zálohu nepodaří vytvořit nebo ověřit, migrace se nespustí a původní databáze zůstane beze změny.
- Hlavní přechod se označí za dokončený až po úspěchu všech dílčích migrací startu. Opakované spuštění hotovou zálohu nepřepíše. Nedokončený přechod další změnu schématu zastaví.

Windows

- Při obnově zálohy, která obsahuje dlouhé cesty, může obnova selhat, pokud je `LongPathsEnabled` nastaveno na 0. Ověřené dočasné řešení je nastavit `LongPathsEnabled` na 1 a Windows restartovat. Postup s oprávněním správce: otevřít Příkazový řádek jako správce, spustit `reg add "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" /v LongPathsEnabled /t REG_DWORD /d 1 /f` a restartovat Windows. Systémové řešení je plánováno do verze 4.4.1.

---

# Verze 4.3.1

Datum vydání:

15. 12. 2026

Změny od veřejné verze 4.3.0.

Kniha úrazů

- Povinné a dosud neodeslané podklady k nemocenskému vstupují do signalizace ZoÚ ve sloupci i v souhrnu. Signalizace je oranžová, bez vlastní lhůty a bez automatického úkolu. Zákonná pojišťovna do vyhodnocení nevstupuje. Případ bez vzniklé sledované povinnosti zůstává bez barvy.
- Aktualizace záznamu po ukončení DPN se zobrazí, když povinnost vznikla nebo je u ní uložený skutečný úkon. Samotný výchozí způsob Portál SÚIP se za evidovaný úkon nebere. Už uložené datum, upřesnění a splnění zůstávají.
- Při situaci Úraz cizího zaměstnance na našem pracovišti se vyžaduje oznámení zaměstnavateli postiženého zaměstnance. Ostatní administrativní povinnosti jeho zaměstnavatele se v této situaci nevyžadují. Před oznámením je ZoÚ oranžové, po oznámení zelené, bez lhůty a bez automatického úkolu. Ostatní situace se nemění.
- Sjednocení evidence aktualizace záznamu o pracovním úrazu na Portálu SÚIP a oprava návaznosti připomínek zajištění podpisů a distribuce aktualizovaného záznamu.
- Dvojklik na aktualizaci záznamu v Nadcházejících a v Připomínkách otevře ohlašovací povinnosti v sekci aktualizace po ukončení DPN. Zajištění podpisů otevře záložku Po ukončení DPN. Distribuce aktualizovaného záznamu otevře ohlašovací povinnosti.
- Závěrečná zpráva uvádí den vzniku pracovněprávního vztahu. Části o nápravných opatřeních a o přílohách ze zprávy zmizely. Evidence opatření, úkolů a příloh v aplikaci zůstává.
- Výpis o pracovním úrazu se ukládá mezi přílohy úrazu a otevírá se tato kopie. Další vytvoření předchozí výpis nesmaže. Kopie je součástí zálohy příloh.
- Odebrání přílohy smaže jen interní kopii ve složce příloh, a to až po uložení změny v evidenci a jen když na soubor nevede žádná další vazba. Původní soubor ani soubor mimo složku příloh se nemaže. Když se kopii nepodaří smazat, příloha ze záznamu zmizí a aplikace na to upozorní.
- Vyšetřování MU a administrativní uzavření pracovního úrazu se navzájem nemění. Když šetření ještě probíhá nebo je odložené, Manažer se před uzavřením případu zeptá a výchozí odpověď je Ne. Kontroly pracovní neschopnosti a záznamu o úrazu zůstávají. Příznak uzavření se přepíše jen při změně volby Případ uzavřen.
- Tlačítko Vyšetřování MU při více spisech jednoho úrazu nabídne výběr. Nedokončená vyšetřování jsou nahoře a v obou skupinách jsou od nejnovějšího data zahájení. Vybraný spis se otevře tlačítkem Otevřít nebo dvojklikem. Jeden spis se otevře přímo a úraz bez vyšetřování dál založí nové. Souhrn Šetření se nemění.
- Souhrn Opatření ukazuje počet neukončených nápravných opatření, ne počet úrazů. Započítá se opatření evidované přímo u úrazu i opatření ze zjištění jeho vyšetřování, včetně opatření čekajícího na kontrolu účinnosti. Každé opatření se počítá jednou. Administrativní úkoly, dokončená a zrušená opatření se nepočítají.
- Lhůty ohlášení a záznamu o úrazu se počítají v českých pracovních dnech a státní svátky se přeskakují, stejně jako termín mimořádné prohlídky. Délka lhůt zůstává. Splněná povinnost si ponechá uloženou lhůtu i při dalším uložení. Při prvním spuštění se posune jen termín aktivního automatického úkolu, kterému svátek lhůtu mění. Dokončený a zrušený úkol, kalendářní připomínky a úkol Ověřit druh pracovního úrazu se nemění.
- Úkol Ověřit druh pracovního úrazu se dokončí, když pracovní neschopnost prokazatelně skončila do tří dnů a druh úrazu tomu odpovídá. Delší ukončená neschopnost bez změny druhu úkol nechá aktivní. Oprava nebo smazání data konce znovu otevře stejný úkol. Při prvním spuštění se takto dokončí jen dosud aktivní úkoly. Dokončené a zrušené se plošně nemění a druh úrazu se sám nepřepisuje.
- Přepočet lhůt a dokončení úkolu Ověřit druh pracovního úrazu se spustí až po úspěšné migraci schématu. Když migrace selže, tyto kroky neproběhnou. Opakované spuštění už hotové kroky neopakuje.
- Před těmito kroky se u existujících dat vytvoří úplná záloha včetně příloh, i když se schéma databáze nemění. Záloha se ověří ještě před první změnou. Když se ji nepodaří vytvořit nebo ověřit, kroky neproběhnou a příznaky jejich dokončení se nezapíší. Nová prázdná databáze se nezálohuje. Další spuštění už tuto zálohu nezakládá znovu a starší zálohy nepřepisuje. Předmigrační záloha při změně schématu zůstává.

Úkoly

- Automatické úkoly Termín ohlášení pracovního úrazu a Termín odeslání Záznamu o pracovním úrazu nelze ručně ukončit, změnit jim termín, zrušit ani smazat. Údaje řízené Knihou úrazů jsou v editoru jen pro čtení. Poznámku a další uživatelské údaje lze doplnit. Vyplnění nebo odstranění data splnění v Knize úrazů stav úkolu aktualizuje a uživatelskou poznámku nepřepíše.

---

# Verze 4.3.0

Datum vydání:

8. 12. 2026

Změny od veřejné verze 4.2.1.

Prověrky BOZP

- Dokončená a rozpracovaná prověrka má neměnný snímek metodiky. Pozdější úprava katalogu otázek historický výsledek nemění.
- Naplánovaná prověrka snímek nemá a dál čte živý katalog. Rozsah oblastí a podoblastí se plánuje před zahájením.
- Příprava rozsahu je ve vlastní záložce před kontrolou.
- Existující snímek se při opakovaném spuštění nepřepisuje.
- Aktualizace aplikace neslučuje distribuční vzor do uživatelského katalogu otázek. Chybějící soubor se smí jednou zkopírovat. Existující oblasti a otázky zůstávají.
- Plánované datum a předpokládaný konec jsou samostatné údaje. Skutečný konec se z nich nedopočítává a historický záznam se nedoplňuje o vymyšlený den.
- Naplánovaná a nezahájená prověrka se ukáže v Agendě, v Nadcházejících a v kalendáři. Prošlý nezahájený plán se objeví v Připomínkách a nezvedne souhrnný počet položek Po termínu.

Editor znalostí

- V editoru lze spravovat oblasti a podoblasti, přesouvat a kopírovat otázky a zadat volitelný požadovaný objektivní důkaz.
- Otázky lze hromadně importovat.
- V editoru jsou aktivní oblasti nad neaktivními. Uložené pořadí uvnitř skupiny se nemění.

Audity a prověrky

- Přehled vypořádání u nevypořádaného úkolu ukáže termín splnění a odpovědnou osobu. U vypořádaného zjištění ukáže datum splnění úkolu.
- Prověrky používají stejný řádek úkolu jako audit.
- Zpráva a podrobná zpráva formulují celkové hodnocení souvisle. Počty od jedné do devíti jsou ve větách slovy, tabulkové přehledy zůstávají v číslicích. Oblasti se vypisují uloženým názvem.
- Text hodnocení neoznačuje výsledek za systémové selhání. Doporučení není totéž co navazující úkol. Zrušený úkol není splněné opatření.
- Výsledek se neuzavře jako vyhovující, pokud zůstaly nehodnocené body nebo body, které nešlo posoudit.
- Výsledek Nevztahuje se se neptá na poznámku a nepočítá se do jmenovatele hodnocení. V roční statistice je vykázaný samostatně. Samotné Nevztahuje se hodnocení neuzavře.

Smlouvy OZO

- Smlouvu lze ukončit. Stav Ukončená se ukáže v evidenci a smlouva se vynechá z pracovní plochy.
- Ukončení neposouvá sjednanou platnost. Při překryvu aplikace navede na skutečné ukončení.
- Roční a chronologická historie končí datem ukončení.

Koordinace BOZP

- Seznam má filtr Aktivní a po otevření ho použije. Koordinace po skončení platnosti se označuje jako Ukončená.

Novinky BOZP

- Agenda má záložku s přehledy a ruční kontrolou. Karta na pracovní ploše přehledy otevře.
- Příprava přehledu je automatická. Zveřejnění přehledu je také automatické a může se zpozdit. Hodina, od které bude nový přehled dostupný, není zaručená.
- Automatické stahování je samostatný krok v aplikaci a je volitelné. Při zapnuté kontrole aplikace od pondělí 9:00 času Europe/Prague ověřuje, zda už je přehled zveřejněný, a neúspěšný pokus opakuje. Tento čas není časem zveřejnění.
- Ruční kontrola zůstává.
- Stahují se jen nové ověřené přehledy. Když se nový seznam nepodaří načíst, zůstane poslední platný stav. Platný prázdný seznam nesmaže uložené týdny.
- Fiktivní zkušební přehled se v Agendě a na pracovní ploše neukazuje mezi běžnými novinkami.
- Složka novinek se ukládá do zálohy. Ve vývojovém režimu lze přehledy číst z místní složky.

Pracovní plocha

- Datum v liště, bez času, se kontroluje každou minutu a při návratu do aplikace.
- Při změně data se obnoví jen právě zobrazený modul. Filtry, vyhledávání, řazení a výběr záznamu zůstávají.
- Neuložený formulář, otevřený dialog, elektronická zkouška a probíhající delší operace obnovení odloží do nejbližšího bezpečného okamžiku. Stejné datum modul znovu nenačítá.
- Stejný den po probuzení počítače se zkontroluje i splatnost automatického stahování Novinek.

Kniha úrazů

- Nový úraz má předvolený vrchní dozor OIP. OBÚ lze zvolit. Uložená hodnota staršího úrazu, včetně prázdné, se nemění.
- Ukazatel Šetření počítá úrazy s otevřeným vyšetřováním ve stavu Probíhá nebo Odloženo, každý úraz jednou a za celou knihu.
- Závěrečná zpráva úrazu nepřebírá nepotvrzené hypotézy z vyšetřování jako příčiny.

Vyšetřování mimořádných událostí

- Vyšetřování lze uzavřít a znovu otevřít. Povinné údaje a stav se uloží společně. Neúplné uzavření nic nezapíše a stav nejde uzavřít jinou cestou.
- Zpráva z vyšetřování se sestaví jen z uložených údajů. Prázdné kapitoly se vynechají a název zprávy odpovídá uloženému stavu spisu.
- Kontrola spisu může úkon doporučit. Sama ho nezaloží a existující úkoly nemění.

Úkoly

- Nedokončený úkol bez vazeb lze smazat, a to i zrušený. Dokončený úkol, úkol čekající na kontrolu a úkol s vazbou smazat nejdou.
- Zrušení úkolu ho dál ponechá v evidenci.

Právní požadavky

- Znění ze seznamu lze převzít až po otevření detailu změny. Nové znění je třeba prohlédnout znovu. Samotné prohlédnutí znění nepřevezme.

Ochrana databáze a času

- Před změnou databáze na verzi 4.3.0 se automaticky vytvoří záloha a ověří se její integrita.
- Když se zálohu nepodaří vytvořit nebo ověřit, migrace se nespustí a původní databáze zůstane beze změny.
- Převod existujících prověrek doplní chybějící snímky. Už uložený snímek, výsledky a uživatelský katalog otázek se nepřepisují. Opakované spuštění zálohu ani snímky nezaloží znovu.
- Windows balíček obsahuje databázi časových pásem, aby šlo určit Europe/Prague i bez systémové databáze zón.

Ověření

- 7. 12. 2026 doběhla modulová regrese všech 861 modulů. Žádný modul nezůstal přerušený, nedokončený ani nespouštěný. Úspěšných modulů bylo 856 a neúspěšných 5. Testů uspělo 7547, neuspělo 7 a 12 jich bylo přeskočeno. Otisk uživatelské databáze se před během a po něm shodoval.
- Tři neúspěšné testy převádějí export do PDF a zůstávají neověřené. LibreOffice ze Snapu se nespustil s hlášením „timeout waiting for snap system profiles to get updated“. Jde o `test_eight_findings_fit_one_a4_page` a `test_unsettled_task_line_keeps_due_date_and_responsible_person` v `tests.test_prehled_vyporadani_export_4a` a o `test_report_matches_audit_task_line_and_completion_date` v `tests.test_prehled_vyporadani_proverky_1`.
- Zbývající čtyři neúspěchy téhož běhu byly textové kontroly celkového hodnocení proti staršímu očekávanému znění. Po 7. 12. se tyto a další dílčí změny ověřovaly jen následnými cílenými testy. Modulová regrese se znovu nespouštěla.
- Pád kompletního běhu `python -m tests` v jednom procesu zůstává nevyřešený. Regrese se proto spouští po modulech.
- Windows instalátor byl sestaven, aplikace se spustila a vytvoření zálohy vrátilo integritu databáze v pořádku. Automatizované testy se na Windows nespouštějí.
- Dostupnost Europe/Prague bez systémové databáze zón, včetně přechodu na letní čas 29. 3. 2026 a zpět 25. 10. 2026, byla cíleně ověřená na Linuxu. V nainstalované Windows aplikaci se tento přechod znovu nezkoušel.
- Běžný a starší linuxový AppImage jsou ze 7. 12. 2026. Windows instalátor je z 8. 12. 2026 a navíc obsahuje databázi časových pásem. Aplikační kód plánování Novinek se mezi balíčky neliší. Starší AppImage nebyl v této přípravě znovu spuštěn na cílovém starším systému.

---

# Verze 4.2.1

Datum vydání:

15. listopadu 2026

Změny od veřejné verze 4.2.0.

Koordinace BOZP

- Splněný úkol předání rizik se při dalším uložení plánovaného stavu bere jako existující vazba. Druhý úkol se nezaloží.
- Následné převzetí rizik má vlastní záznam, historii oprav a dialog. Původní dohoda o předání se nemění.
- Převzetí se promítne do úkolu a do stavu předání.
- Stejnou činnost dodavatele lze zapsat ve více oddělených termínech. Duplicita se odmítne jen při shodném zaměstnavateli, místě, názvu a obou datech.
- Dokument z katalogu rizik dodavatelů lze ke koordinaci připojit odkazem, bez kopie souboru. Příloha B ho vypíše spolu s následným převzetím.
- Příloha předaná při koordinaci a příloha následného převzetí se zapíší do katalogu odkazem na už uložený soubor. Oprava data u stejné přílohy se promítne jen do odpovídajícího dokumentu katalogu.

Řízení rizik

- Rizika dodavatelů jsou samostatná evidence firem a převzatých dokumentů. Název firmy lze doplnit z ARES.
- Seznam ukazuje jednu firmu na řádek. Dokumenty se spravují v detailu. Datum zpracování zůstává nezávislé na datu převzetí.
- Firmu v katalogu lze vyhledat podle IČO. Uložené IČO se při hledání nemění a nejednoznačná shoda firmu nepřiřadí.

Kniha úrazů

- Aktualizace záznamu po DPN se nezobrazí, pokud DPN nevznikla. Historicky vyplněné řádky zůstanou uložené a sekce se vrátí až po ukončení dodatečně vzniklé DPN.

Audity

- Text zjištění z předchozích auditů zůstává celý. Do přehledu se už nebere jen první řádek oříznutý na 120 znaků.
- Plánovaný audit se sám ukáže v Agendě. Jde o audit s datem, který ještě nebyl zahájen ani ukončen.
- Stejný plán je na pracovní ploše v Nadcházejících a v kalendáři v den auditu.
- Prošlý nezahájený audit se objeví v Připomínkách.
- Tyto plány se nepočítají do souhrnného počtu položek Po termínu.

Vyšetřování mimořádných událostí

- Spis má datum a čas vzniku události. U úrazu se při prvním uložení převezmou ze zdrojového záznamu. Starší spis se při otevření nepřepisuje a prázdný čas se nedoplňuje na půlnoc.
- Běžný čas se ukládá jako hodiny a minuty, čas zařízení včetně sekund. Neúplný nebo historický text zůstane beze změny a neblokuje uložení, dokud ho uživatel sám neupraví do neplatné podoby.
- Datum a čas téže události jsou na jednom řádku v oznámení, zajištění důkazů, milníku časové osy i u lékařské prohlídky.
- Záložka Přílohy na konci spisu ukazuje všechny přílohy vyšetřování jen ke čtení. Zařazení se bere z existující vazby nebo z předpony názvu. Soubory se nekopírují a záznamy příloh se nemění.
- U školení lze vyplnit platnost do. Prázdná hodnota zůstane prázdná. U zkoušek platnost beze změny znamená platnost bez časového omezení; rok 2999 se nepřepisuje.

Testy

- Po úspěšném uložení odpovědí papírového testu se sám otevře detail zkoušky.
- Výsledek Vyhověl(a) nebo Nevyhověl(a) je zvýrazněný.
- Detail vypíše chybně zodpovězené a nezodpovězené otázky. Když žádné nejsou, prázdný seznam se neukáže.
- Zrušené nebo neúspěšné uložení detail neotevře. Zkouška zůstane v původním stavu.

Ochrana databáze

- Před změnou databáze na verzi 4.2.1 se automaticky vytvoří záloha a ověří se její integrita.
- Když se zálohu nepodaří vytvořit nebo ověřit, migrace se nespustí a původní databáze zůstane beze změny.

---

# Verze 4.2.0

Datum vydání:

3. 11. 2026

Změny od veřejné verze 4.1.3.

Periodické činnosti a Roční plán

- Činnost má pevný kalendářní rytmus: počáteční měsíc, rok a interval v měsících. Provedení řadu neposouvá a historie zůstává. Posun od data provedení platí jen u tohoto způsobu výpočtu.
- Opakované provedení ve stejné periodě neotevře další období před koncem termínu. Změna způsobu výpočtu se projeví až po potvrzení.
- Každý měsíc má vlastní výskyt. Přesun a „Nevykoná se“ mění jen vybraný měsíc. Pevná řada a ruční položky plánu zůstávají.
- Stavy K naplánování, Naplánováno a Nevykoná se se poznají podle úkolu, události a rozhodnutí.
- Úkol nebo událost vznikne až po uložení v editoru. Zavření dialogu samo nic nezaloží.
- Uložit nechá editor otevřený, Uložit a zavřít ho zavře a Zavřít se zeptá na neuložené změny. Nová činnost se uložením nezdvojí.
- Tabulka historie se roztáhne na šířku okna. Delší poznámka se ukáže v nápovědě.

Agenda a přehledy

- Agenda, Nadcházející, Co hoří a kalendář ukazují úkoly a události. Samotný periodický termín mezi nimi není.
- Na nezpracovaný měsíc Ročního plánu upozorňuje připomenutí. Zdroj se jmenuje Roční plán.
- Z události lze uložit šablonu, aniž by se událost změnila. Šablona převezme organizátora jako osobu i jako THP.
- Uložit nechá editor události otevřený, Uložit a zavřít ho zavře a Zavřít se zeptá na neuložené změny. Opakované uložení nové události nezaloží druhý záznam.

Kniha úrazů

- Editor úrazu, vyšetřování mimořádné události i ohlašovací povinnosti se ukládají stejně: Uložit nechá formulář otevřený, Uložit a zavřít ho zavře a Zavřít se zeptá na neuložené změny.

Audity

- Tisk programu auditu má stejné procesy, oblasti a otázky ve stejném pořadí jako program v aplikaci.
- Připravený audit se tiskne ze zmrazené metodiky. Pozdější úprava katalogu tisk nezmění.
- Nepřipravený audit dál vychází z aktuálního katalogu.

Koordinace BOZP

- Název akce je povinný. U ručně zadané organizace je povinný i její název.
- Deaktivace opatření změní jen opatření otevřené koordinace.

Řízení rizik

- Jednoznačný předpis se do balíku přiřadí jako dosud.
- Když citaci odpovídá více dokumentů, vazba se nevytvoří a aplikace uvede důvod. Už uložené vazby zůstanou.
- Dokument určený identifikátorem se nepovažuje za nejednoznačný jen kvůli stejnému názvu jiného dokumentu.

Státní dozor

- Poznámka k námitkám se ukládá se závěrem.
- Uložení nezruší vypořádání, které uživatel v editoru nezměnil.
- Stav zjištění a datum vypořádání patří k sobě.
- Administrativní datum uzavře kontrolu. Odmítnuté uzavření nechá původní stav.
- Uložit a zavřít u prázdné změny nezůstane zapnuté.

Testy

- Editor testu lze maximalizovat tlačítkem v titulku. Tabulky okruhů využijí volnou výšku okna.

Přechod ze starší databáze

- Před zápisem Ročního plánu se databáze 4.1.3 zálohuje.
- Starší databáze se doplní tak, aby šly dál otevřít úkoly, audity a právní předpisy. Uložené údaje se nemění.

---

# Verze 4.1.3

Datum vydání:

22. 10. 2026

Nové funkce

- Zaměstnanci se sjednocují do centrální evidence v Nastavení. Formulář navazuje na dosavadní evidenci THP a údaje zaměstnance se ukládají na jednom místě.
- Zkoušku lze připravit pro zaměstnance z centrální evidence, a to i jako hromadné papírové testy.
- Zaměstnance z modulu Testy lze s centrální evidencí propojit ručně. Propojení vznikne jen po výslovném potvrzení a chybějící údaje se převezmou až po schválení návrhu.

Změny funkcí

- Modul Testy už zaměstnance nezakládá ani neupravuje. Příprava zkoušky vyžaduje zaměstnance z centrální evidence a jeho zdroj se určí výslovně.
- Historie zkoušek zůstává. Dosavadní zkoušky se samy nepřenášejí a dál patří k původní evidenci modulu Testy. Zrušit lze jen přesně potvrzené propojení.
- Sledování platnosti rozlišuje zdroj zaměstnance. U propojeného zaměstnance je platnost v jednom přehledu.
- Výběr zaměstnance se řadí příjmením, jménem, tituly a číslem. Osobní číslo není povinné a v seznamu jsou vidět i neúplné záznamy.
- Dosavadní výběry vedoucích zaměstnanců dál nabízejí jen THP.

Opravy chyb

- Oprava databázových vazeb tabulek zkoušek. Po přejmenování tabulek cizí klíče znovu ukazují na platné tabulky a historie zkoušek zůstává.
- Zavření pracovního úrazu se zeptá na neuložené změny.
- Záznam otevřený z úkolu už nezůstane viset bez možnosti ovládání. Při otevřeném úkolu zůstane zdrojový záznam vidět a aktivní je dialog úkolu.
- Hláška o chybějících údajích zaměstnance je v prvním pádu.

---

# Verze 4.1.2

Datum vydání:

15. 10. 2026

Opravy

- Uložení se potvrdí jen po skutečné změně a úspěšném zápisu. Týká se zaměstnavatele, úkolů, auditů včetně mimořádné otázky, externího auditu, prověrek, právních požadavků, katalogu rizik, identifikace nebezpečí, revize opatření, ročního plánu, periodických činností, smluv OZO, státního dozoru, koordinační schůzky a předání rizik. Když se uložení nepodaří, dialog zůstane otevřený a rozepsané údaje zůstanou.
- Úprava právního požadavku už nezaloží druhý záznam a nesmaže needitovaná pole: vstupy a výstupy procesu, termíny ověření, stav plnění a vazbu na ustanovení.
- U koordinační schůzky se text dohody a předání rizik ukládají spolu s rozpracovanou schůzkou. Přepnutí záložky rozepsaný text nepřepíše. V závěrečných ustanoveních protokolu je opravený tvar „zákoníku práce“.
- Kontrola kontaktů HZS čte stránku Základní kontakty a nenahrazuje název sboru názvem kraje.

---

# Verze 4.1.1

Datum vydání:

9. 10. 2026

Opravy

- Oprava kompatibility modulu Testy s Windows. Aplikace při spuštění už nespadne.

---

# Verze 4.1.0

Datum vydání:

9. 10. 2026

Nové funkce

- Modul Testy: evidence zkoušených a oprávnění ke zkoušení, banka písemných otázek, ústní okruhy, definice testů, příprava zkoušky s neměnným zadáním, elektronické i papírové provedení, vyhodnocení, protokol, příloha podepsaného protokolu, sledování platnosti, souhrn na nástěnce a tisk studijních otázek se správnými odpověďmi.
- Přehledy vypořádání zjištění z auditů, včetně historie stavů, uložených snímků a exportu do ODT.
- Přehled vypořádání zjištění z dokončených prověrek.
- Tisk změn od posledního auditu v podrobné zprávě i v protokolu.

Vylepšení

- Horní lišta Auditů je dvouřádková.
- Přehled vypořádání má srozumitelnější souhrn, novější přehled je první a neobsahuje kumulativní statistiky.
- Uložení auditu a prověrky se potvrdí.
- Přehled auditů má upravené sloupce a krátké popisky. Oba tiskové dokumenty auditu ponechávají název programu. V dialogu úkolu je pracoviště za odpovědným.
- Elektronický test, ústní část, tištěný test a protokol jsou čitelnější. Evidence pohlaví v protokolu není.

Opravy

- Zapracování návrhu katalogu rizik už neselže, když se opatření přiřazuje k hodnocení.
- Uložení zjištění a úkolů auditu a prověrky proběhne celé, nebo se neuloží vůbec.
- Opravený tisk papírového testu, zadání papírových odpovědí a zobrazení vyhodnocení.
- U zkoušek je chráněný časový limit, ukládání protokolů, velikost PDF, cesty a integrita obrázků a vyhodnocení se ukládá v jedné transakci. Zkoušku lze zablokovat a technicky ukončit.

---

# Verze 4.0.10

Datum vydání:

4. 10. 2026

Audity: při plánování programu se auditované procesy střídají mezi provozy, aby se stejná skladba neopakovala na všech pracovištích stejně. Kontrola změn právních předpisů běží spolehlivěji na pozadí a při chybě zapíše podrobnosti do diagnostického logu. U zaměstnavatele se Hlavní CZ-NACE zobrazuje jako kód a název činnosti. Má-li subjekt v ARES více činností, hlavní se vybere ručně a první položka seznamu se už nepovažuje za převažující. Uložení údajů zaměstnavatele se potvrdí. Při odchodu s neuloženými změnami se aplikace zeptá, zda je uložit.

---

# Verze 4.0.9

Datum vydání:

2. 10. 2026

Audity: sjednocení názvu protokolu a úprava tisku auditních tvrzení. Výsledný dokument interního auditu je terminologicky sjednocen na „Protokol z interního auditu“. Označení „Protokol z interního auditu“ je použito v hlavním nadpisu i v zápatí dokumentu. V tisku auditních tvrzení byl mírně rozšířen sloupec „Způsob ověření“, aby se hodnota „Dokumentace“ zobrazovala na jednom řádku.

---

# Verze 4.0.8

Datum vydání:

1. 10. 2026

Audity: podpora vícedenních auditů a sjednocení pořadí auditních tvrzení. Do Spisu auditu bylo doplněno nepovinné Předpokládané datum ukončení. U zahájeného vícedenního auditu používá Agenda toto datum pro hlídání termínu; pokud není vyplněné, zachovává se dosavadní chování podle Data zahájení. Význam Plánovaného data, Data zahájení a skutečného dokončení auditu se nemění. Tisk Auditních tvrzení u připraveného auditu používá stejné pořadí řídicích procesů, oblastí a tvrzení jako samotné provádění auditu. Mimořádná ověření zůstávají při tisku za běžnými tvrzeními.

---

# Verze 4.0.7

Datum vydání:

25. 9. 2026

Audity: dokončení nového životního cyklu plánování, přípravy a provádění auditů. Ručně založený audit používá vědomý postup Založit → Připravit → Zahájit. U ručního auditu lze před přípravou určit rozsah auditu výběrem řídicích procesů; bez zvoleného rozsahu jej nelze připravit. Program auditů považuje návštěvu za splněnou až po skutečném dokončení navázaného auditu. Samotné založení nebo probíhající audit se jako dokončený nezapočítává. Dokončení auditu, návštěvy programu, jejích procesů a mimořádných ověření probíhá atomicky. Při chybě se přechod do stavu Dokončeno neuloží částečně.

---

# Verze 4.0.6

Datum vydání:

25. 9. 2026

Audity: oddělení plánování, přípravy a skutečného zahájení auditu. Plánovaný audit lze založit bez data zahájení, snapshot vzniká až vědomou funkcí Připravit audit a skutečné provádění vyžaduje Datum zahájení.

---

# Verze 4.0.5

Datum vydání:

24. 9. 2026

RPP a rizika: Open Data import, nevyřešené právní odkazy AI a úprava výběru Platí pro

---

# Verze 4.0.4

Datum vydání:

22. 9. 2026

Rizika: oddělení lokálních úprav provozu a bezpečná aktualizace z Masteru

---

# Verze 4.0.3

Datum vydání:

22. 9. 2026

Rizika: relevance zásad bezpečné práce podle ohrožených skupin

---

# Verze 4.0.2

Datum vydání:

21. 9. 2026

Agenda: ukončené úkoly ve filtrech Splněné a Vše

---

# Verze 4.0.1

Datum vydání:

15. 9. 2026

Zvýšení verze aplikace. Program, dialog O programu a balicí metadata se identifikují jako Manažer BOZP 4.0.1.

---

# Verze 4.0.0

Datum vydání:

14. 9. 2026

Před vydáním 4.0.0 prošel Manažer BOZP systematickým interním bezpečnostním review produkčního kódu. Nalezené potvrzené problémy byly opraveny a pokryty regresními testy. Nešlo o nezávislý profesionální penetrační test ani bezpečnostní certifikaci.

## Bezpečnost a ochrana dat

- omezení cest souboru znalosti, příloh a referenčních fotografií na určená úložiště
- bezpečnější práce s importy, přílohami a ODT, včetně odstranění aktivního obsahu z exportních šablon
- zpevnění HTTPS komunikace ARES a e-Sbírky (pouze HTTPS, allowlist hostů, ruční redirecty, limit velikosti odpovědi)
- ochrana lokálních dat a dočasných souborů
- atomická migrace unikátního omezení ročních zpráv auditů
- sjednocení automatických safety záloh na formát mbbackup
- připnutí přímých runtime závislostí, PyInstalleru a linuxdeploy

## Další změny od 3.4.5

- evidence změn právních požadavků a práce s novelizací bez přepisu používaného znění
- záložka Po ukončení DPN a související povinnosti v Knize úrazů
- nesblokování okna při tvorbě a obnově zálohy
- export plánu interních auditů do ODT a další úpravy přehledů auditů a prověrek

---

# Verze 3.4.5

Datum vydání:

27. 8. 2026

Zvýšení verze aplikace. Program, dialog O programu a balicí metadata se identifikují jako Manažer BOZP 3.4.5.

---

# Verze 3.4.0

Datum vydání:

7. 8. 2026

Významné rozšíření práce s agendou, událostmi a šablonami, sjednocení UX a úpravy Knihy úrazů.

---

## Hlavní novinky

### Agenda

- společný přehled úkolů a událostí
- sjednocený vstup k zakládání a úpravám
- zjednodušená práce se šablonami událostí (Nová událost ze šablony, správa šablon bez zavírání výběru)

### Události

- ergonomie editoru a výběru osob
- priority událostí
- našeptávání místa z pracovišť
- externí účastníci
- kontrola minulého termínu a časových konfliktů

### Šablony událostí

- zakládání události ze šablony
- samostatná správa šablon
- sjednocení lišty editoru šablon
- automatická synchronizace dialogu výběru při změnách ve správě

### Kalendář

- zobrazení událostí v kalendáři
- delší a stabilní tooltipy

### Kniha úrazů

- přesun akcí ohlášení do přehledu úrazů
- Ohláška odborové organizaci
- sjednocení aktivace tlačítek

### UX standardy

- jednotné názvosloví a standardní komponenty
- sjednocení akcí Otevřít / Upravit
- jednotná horní lišta modulů
- sjednocení aktivace tlačítek napříč moduly
- výraznější zvýraznění aktivního modulu v levém menu

### Podobnosti a správa dat

- analýza podobností mezi oblastmi
- správa zkontrolovaných dvojic a možnost jejich vrácení do analýzy

---

## Podporované platformy

- Linux
- Windows

---

# Verze 3.1.0

Datum vydání:

10. 7. 2026

První stabilní vydání nové generace Manažera BOZP.

---

## Hlavní novinky

### Registr právních požadavků

Nový modul pro správu právních požadavků organizace.

Obsahuje:

- evidenci právních předpisů
- evidenci jednotlivých ustanovení
- registr řídicích procesů
- správu sankcí
- kontroly změn legislativy
- evidenci zjištěných změn
- právní podklady procesů
- vazby mezi procesy
- slučování procesů
- diagnostiku registru
- import právních předpisů
- import a export registru

---

### Řídicí procesy

Nově podporují:

- hierarchii procesů
- vlastníka procesu
- vstupy procesu
- výstupy procesu
- způsob plnění
- stav plnění
- periodické ověřování
- automatický výpočet dalšího ověření
- právní podklady
- sankce
- automatické použití v auditních metodikách
- ruční vazby
- globální vyhledávání
- import a export

---

### Globální vyhledávání

Nová centrální navigace programu.

Vyhledává:

- řídicí procesy
- právní předpisy
- úkoly

Architektura je připravena pro postupné zapojení všech ostatních modulů.

---

### Správa dat

Nový servisní modul.

Obsahuje:

- Souhrn stavu dat
- Kompletní zálohu programu
- Kompletní obnovu programu
- Přenos registru právních požadavků
- Správu číselníků
- Diagnostiku

---

## Bezpečnost dat

Významně přepracován systém zálohování.

Nově:

- kompletní záloha programu
- ověřování integrity záloh
- automatická bezpečnostní záloha před obnovou
- přehled obsahu záloh
- otevření umístění záloh
- centrální Správa dat

---

## Audit systému řízení

Rozšířena integrace s řídicími procesy.

Editor metodiky nyní podporuje:

- vazby na řídicí procesy
- automatickou normalizaci starších metodik
- vyšší kompatibilitu mezi verzemi JSON

---

## Uživatelské prostředí

Vylepšeno:

- Dashboard
- Globální vyhledávání
- Přehled řídicích procesů
- Filtry
- Dialogy
- Modální okna
- Správa záloh
- Správa číselníků

---

## Architektura

Projekt byl sjednocen.

Vznikly společné služby pro:

- zálohování
- obnovu
- export
- import
- správu registru
- správu číselníků
- globální vyhledávání

Byly odstraněny duplicitní implementace.

---

## Podporované platformy

- Linux
- Windows

---

## Směr dalšího vývoje

Další rozvoj bude zaměřen zejména na:

- Registr rizik
- Prověrky BOZP
- Audity systému řízení
- Vyšetřování mimořádných událostí
- Knihu úrazů
- Rozšíření globálního vyhledávání
- Další propojení jednotlivých modulů

---

## Poděkování

Manažer BOZP vzniká jako otevřený projekt založený na dlouholetých praktických zkušenostech z oblasti BOZP, interních auditů a prevence rizik.

Na návrhu architektury, analýze problémů a tvorbě návrhů se významně podílejí moderní nástroje umělé inteligence, zejména ChatGPT společnosti OpenAI a Cursor AI.

Velké poděkování patří všem vývojářům těchto nástrojů. Jejich práce umožňuje věnovat více času řešení odborných problémů BOZP a méně času rutinním programátorským činnostem.

---

## Licence

Projekt je připravován jako open-source software pod licencí GNU GPL v3.
