# Příprava historických dat pro import

Importní formát je JSON verze 1.0. Schéma je v souboru
`historicke_urazy_v1.schema.json`. Vzor je v souboru
`priklad_historicke_urazy_v1.json`.

Manažer BOZP import jen načte, ověří a uloží. Nepoužívá umělou
inteligenci ani internetovou službu. Neplatná data sám neopravuje.
Chybějící hodnotu nenahrazuje nulou. Při chybě nezapíše nic.

## Co soubor obsahuje

- `format` musí být `manazer-bozp-historicke-urazy`.
- `verze` musí být `1.0`.
- `davka.oznaceni` je povinný název dávky.
- `urazy` jsou jednotlivé anonymizované pracovní úrazy.
- `souhrny` jsou měsíční nebo roční agregované údaje.
- `vstupy` jsou historické statistické vstupy, měsíční nebo roční.

U jednotlivého úrazu je povinný jen `rok_vzniku`. Ostatní údaje
uveďte jen tehdy, když je historický zdroj opravdu obsahuje.

## Co se nesmí doplňovat

- Neznámé datum vzniku úrazu nechte prázdné. Nevytvářejte 1. leden
  ani jiný náhradní den.
- Neznámý čas vzniku úrazu ani neznámé místo vzniku úrazu neodhadujte
  a nenahrazujte jiným polem.
- Chybějící počet, délku, hodiny ani průměr nenahrazujte nulou.
  Nulu uveďte jen tehdy, když zdroj říká, že hodnota je nula.
- Prázdný text nebo vynechané pole znamená chybějící údaj.
- Stav, který zdroj neuvádí, ponechte `Nezjištěno` nebo pole vynechte.
- Údaj `dpn_delsi_nez_3` je nepovinný a má hodnoty `Ano`, `Ne`, nebo
  `Nezjištěno`. Lze ho uvést i tehdy, když je DPN `Ano` a přesná délka
  DPN není známá. Z pouhého stavu DPN `Ano` ho nedoplňujte.
  Potvrzené `Ano` znamená úraz s DPN delší než 3 dny, ale neurčuje
  počet dnů DPN. Starší soubory bez tohoto pole zůstanou platné
  a údaj zůstane nezjištěný.
- Odpracovanou dobu od začátku směny uveďte jako `doba_od_zacatku_smeny`
  ve tvaru `HH:MM`. Vynechané pole nebo `null` znamená nezjištěno.
  Hodnota `00:00` je známá nula. Starší soubory bez tohoto pole zůstanou platné.
- Čas vzniku úrazu uveďte jako `cas_urazu` ve tvaru `HH:MM` v rozsahu
  `00:00` až `23:59`. Tento údaj není doba od začátku směny a nesmí se
  z ní odvozovat. Vynechané pole nebo `null` znamená nezjištěno.
  Starší soubory bez tohoto pole zůstanou platné.
- Místo vzniku úrazu uveďte jako `misto_urazu`. Jde o konkrétní místo,
  kde k úrazu došlo. Není to organizační pracoviště `pracoviste` ani
  charakteristika pracoviště `charakteristika_pracoviste`. Tyto údaje
  se navzájem nenahrazují. Vynechané pole nebo `null` znamená nezjištěno.
  Starší soubory bez tohoto pole zůstanou platné.

## Klasifikace zdrojů a příčin

Hodnotu zdroje a příčiny ponechte v původním znění nebo kódu.
Do `klasifikace_zdroju` a `klasifikace_pricin` zapište název číselníku,
ze kterého hodnota pochází. Staré kódy nepřevádějte na současné
číselníky. Současné číselníky v balíčku slouží jen jako podklad.

## Období a překryv

Historický údaj musí ležet celý před hranicí živé evidence, pokud je
hranice stanovena. Jednotlivé úrazy a souhrn téhož období se nesmí
překrývat. Měsíční a roční souhrn téhož roku se nesmí překrývat.
Stejná data nelze importovat podruhé.

## Osobní údaje

Soubor nesmí obsahovat jméno, osobní číslo, datum narození, adresu,
telefon, e-mail, zdravotní pojišťovnu ani jiný údaj, podle kterého
lze určit osobu. Věk uveďte jen v dokončených letech, délku
zaměstnání jen v dokončených měsících.

## Postup

1. Připravte anonymizovaná data podle schématu.
2. Uložte je jako JSON v kódování UTF-8.
3. V Manažeru nejprve spusťte náhled validace. Náhled do databáze
   nezapisuje.
4. Import spusťte jen tehdy, když náhled neobsahuje chyby.
   Upozornění import nezastaví, ale je potřeba je přečíst.
