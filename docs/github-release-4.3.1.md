# Manažer BOZP 4.3.1

Verze 4.3.1 navazuje na veřejné vydání 4.3.0. Datum vydání je 15. 12. 2026.

Před aktualizací vytvořte úplnou zálohu ve Správě dat a uložte ji mimo datový adresář aplikace. Vlastní záloha předem je potřeba i přesto, že aplikace si u existujících dat vytvoří ještě svou zálohu.

Pro instalaci stačí stáhnout a spustit příslušný instalační balíček pro váš operační systém. Soubor SHA256SUMS slouží pouze k volitelnému ověření integrity stažených souborů a není pro instalaci ani používání programu potřeba.

### Balíčky

- Linux: `Manazer-BOZP-4.3.1-x86_64.AppImage`
- Starší Linux, sestaveno na Ubuntu 22.04: `Manazer-BOZP-4.3.1-oldlinux-x86_64.AppImage`
- Windows 10/11: `Manazer_BOZP_4_3_1_Setup.exe`

Kontrolní součty jsou v souboru `SHA256SUMS` přiloženém k vydání.

### 🎬 Videonávody a ukázky programu

Na oficiálním YouTube kanálu najdete představení Manažera BOZP, ukázky jednotlivých modulů, návody k jejich používání i přehledy novinek.

**▶️ [Navštívit YouTube kanál Manažer BOZP](https://www.youtube.com/@ManazerBOZP)**

## Novinky

Změny od veřejné verze 4.3.0.

Kniha úrazů

- Povinné a dosud neodeslané podklady k nemocenskému vstupují do signalizace záznamu o úrazu. Signalizace je oranžová, bez vlastní lhůty a bez automatického úkolu. Zákonná pojišťovna do vyhodnocení nevstupuje. Případ bez vzniklé sledované povinnosti zůstává bez barvy.
- Aktualizace záznamu po ukončení pracovní neschopnosti se zobrazí, když povinnost vznikla nebo je u ní uložený skutečný úkon. Samotný výchozí způsob Portál SÚIP se za evidovaný úkon nebere. Už uložené datum, upřesnění a splnění zůstávají.
- Při situaci Úraz cizího zaměstnance na našem pracovišti se vyžaduje oznámení zaměstnavateli postiženého zaměstnance. Ostatní administrativní povinnosti jeho zaměstnavatele se v této situaci nevyžadují. Před oznámením je záznam oranžový, po oznámení zelený, bez lhůty a bez automatického úkolu. Ostatní situace se nemění.
- Evidence aktualizace záznamu na Portálu SÚIP je sjednocená. Připomínky zajištění podpisů a distribuce aktualizovaného záznamu na ni navazují.
- Dvojklik na aktualizaci záznamu v Nadcházejících a v Připomínkách otevře ohlašovací povinnosti v sekci aktualizace po ukončení pracovní neschopnosti. Zajištění podpisů otevře záložku Po ukončení DPN. Distribuce aktualizovaného záznamu otevře ohlašovací povinnosti.
- Závěrečná zpráva uvádí den vzniku pracovněprávního vztahu. Části o nápravných opatřeních a o přílohách ze zprávy zmizely. Evidence opatření, úkolů a příloh v aplikaci zůstává.
- Výpis o pracovním úrazu se ukládá mezi přílohy úrazu a otevírá se tato kopie. Další vytvoření předchozí výpis nesmaže. Kopie je součástí zálohy příloh.
- Odebrání přílohy smaže jen interní kopii ve složce příloh, a to až po uložení změny v evidenci a jen když na soubor nevede žádná další vazba. Původní soubor ani soubor mimo složku příloh se nemaže. Když se kopii nepodaří smazat, příloha ze záznamu zmizí a aplikace na to upozorní.
- Vyšetřování mimořádné události a administrativní uzavření pracovního úrazu se navzájem nemění. Když šetření ještě probíhá nebo je odložené, Manažer se před uzavřením případu zeptá a výchozí odpověď je Ne. Kontroly pracovní neschopnosti a záznamu o úrazu zůstávají. Příznak uzavření se přepíše jen při změně volby Případ uzavřen.
- Tlačítko Vyšetřování MU při více spisech jednoho úrazu nabídne výběr. Nedokončená vyšetřování jsou nahoře. Vybraný spis se otevře tlačítkem Otevřít nebo dvojklikem. Jeden spis se otevře přímo a úraz bez vyšetřování dál založí nové. Souhrn Šetření se nemění.
- Souhrn Opatření ukazuje počet neukončených nápravných opatření, ne počet úrazů. Započítá se opatření evidované přímo u úrazu i opatření ze zjištění jeho vyšetřování, včetně opatření čekajícího na kontrolu účinnosti. Každé opatření se počítá jednou. Administrativní úkoly, dokončená a zrušená opatření se nepočítají.
- Lhůty ohlášení a záznamu o úrazu se počítají v českých pracovních dnech a státní svátky se přeskakují, stejně jako termín mimořádné prohlídky. Délka lhůt zůstává. Splněná povinnost si ponechá uloženou lhůtu i při dalším uložení. Při prvním spuštění se posune jen termín aktivního automatického úkolu, kterému svátek lhůtu mění. Dokončený a zrušený úkol, kalendářní připomínky a úkol Ověřit druh pracovního úrazu se tím nemění.
- Úkol Ověřit druh pracovního úrazu se dokončí, když pracovní neschopnost prokazatelně skončila do tří dnů a druh úrazu tomu odpovídá. Delší ukončená neschopnost bez změny druhu úkol nechá aktivní. Oprava nebo smazání data konce znovu otevře stejný úkol. Při prvním spuštění se takto dokončí jen dosud aktivní úkoly. Dokončené a zrušené se plošně nemění a druh úrazu se sám nepřepisuje.

Úkoly

- Automatické úkoly Termín ohlášení pracovního úrazu a Termín odeslání Záznamu o pracovním úrazu nelze ručně ukončit, změnit jim termín, zrušit ani smazat. Údaje řízené Knihou úrazů jsou v editoru jen pro čtení. Poznámku a další uživatelské údaje lze doplnit. Vyplnění nebo odstranění data splnění v Knize úrazů stav úkolu aktualizuje a uživatelskou poznámku nepřepíše.

Ochrana dat při aktualizaci

- Přepočet lhůt a dokončení úkolu Ověřit druh pracovního úrazu se spustí až po úspěšné migraci schématu. Když migrace selže, tyto kroky neproběhnou. Opakované spuštění už hotové kroky neopakuje.
- Před těmito kroky se u existujících dat vytvoří úplná záloha včetně příloh, i když se schéma databáze nemění. Záloha se ověří ještě před první změnou. Když se ji nepodaří vytvořit nebo ověřit, kroky neproběhnou a příznaky jejich dokončení se nezapíší. Nová prázdná databáze se nezálohuje. Další spuštění už tuto zálohu nezakládá znovu a starší zálohy nepřepisuje. Předmigrační záloha při změně schématu zůstává.
- Tato automatická záloha nenahrazuje vlastní zálohu vytvořenou předem. Soubor nastavení vzhledu se do ní vloží jen tehdy, když už v okamžiku prvního spuštění existuje.

## Ověření a omezení

- 14. 12. 2026 doběhla modulová regrese po doplnění automatické aktualizační zálohy. Z 875 modulů bylo 872 úspěšných a 3 neúspěšné. Žádný modul nezůstal přerušený, nedokončený ani nespouštěný. Testů uspělo 7643, neuspělo 6 a 12 jich bylo přeskočeno. Časový limit modulu byl 300 sekund. Otisk uživatelské databáze a příloh se před během a po něm shodoval.
- Tři neúspěšné testy převádějí export do PDF a zůstávají neověřené. V tomto běhu nebyl LibreOffice na cestě programu, takže testy skončily dřív, než převod začal. Jde o `test_eight_findings_fit_one_a4_page` a `test_unsettled_task_line_keeps_due_date_and_responsible_person` v `tests.test_prehled_vyporadani_export_4a` a o `test_report_matches_audit_task_line_and_completion_date` v `tests.test_prehled_vyporadani_proverky_1`.
- Zbývající tři neúspěchy téhož běhu byly zastaralá očekávání testů pomocníka vydání. Testy se poté upravily a modul `tests.test_release_helper_1` prošel cíleně, 8 testů z 8. Kompletní regrese se po této úpravě znovu nespouštěla.
- Pád kompletního běhu `python -m tests` v jednom procesu zůstává nevyřešený. Regrese se proto spouští po modulech.
- Běžný a starší linuxový AppImage jsou ze 14. 12. 2026. Oba se spustily v izolaci a hlásí verzi 4.3.1. Na izolované kopii databáze 4.3.0 vznikla před změnou dat záloha `pred-aktualizaci-4.3.1`, prošla kontrolou integrity se stavem použitelná s varováním a zachovala historický záznam i přílohu. Varování se týká jen chybějícího souboru nastavení vzhledu, ne databáze ani příloh. Původní předmigrační záloha zůstala beze změny. Starší AppImage se v této přípravě znovu nespouštěl na cílovém starším systému.
- Windows instalátor je z 15. 12. 2026, byl prakticky ověřen a v informacích o souboru má ProductVersion 4.3.1. Automatizované testy se na Windows nespouštějí.
