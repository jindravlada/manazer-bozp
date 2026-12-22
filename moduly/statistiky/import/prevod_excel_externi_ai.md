# Převod anonymizovaných tabulek Excel do JSON pomocí externí AI

Tento postup je určený pro uživatele. Manažer BOZP žádnou AI ani
internetovou službu nespouští a k převodu ji nepotřebuje.

## Než data předáte externí AI

1. Z tabulky odstraňte jméno, osobní číslo, datum narození, adresu,
   telefon, e-mail, zdravotní pojišťovnu, rodné číslo a každý další
   údaj, podle kterého lze určit osobu.
2. Ponechte jen statistické údaje: rok vzniku, případně měsíc nebo
   skutečně známé datum, druh úrazu, DPN, hospitalizaci, následky,
   pracoviště, charakteristiku pracoviště, místo vzniku úrazu, čas
   vzniku úrazu, dobu od začátku směny, profesi, věk v letech, délku
   zaměstnání v měsících, zdroj, příčinu a označení použitého číselníku.
3. Pokud si nejste jisti, že je tabulka anonymní, externí AI ji
   nepředávejte.

## Zadání pro externí AI

Požádejte externí AI o převod přiložené anonymizované tabulky do JSON
podle souboru `historicke_urazy_v1.schema.json`. Přiložte také
`priklad_historicke_urazy_v1.json` a `priprava_dat.md`.

Výslovně uveďte:

- Výstup musí být jen JSON podle schématu verze 1.0.
- Chybějící hodnotu má ponechat jako `null` nebo pole vynechat.
- Nesmí doplnit nulu místo chybějící hodnoty.
- Nesmí vymyslet datum úrazu, pokud ve zdroji není.
- Čas vzniku úrazu `cas_urazu` má uvést jen tehdy, když ho zdroj
  opravdu obsahuje, a to ve tvaru `HH:MM` v rozsahu `00:00` až `23:59`.
  Nesmí ho odvodit z doby od začátku směny `doba_od_zacatku_smeny`
  ani tyto dva údaje zaměnit.
- Místo vzniku úrazu `misto_urazu` má uvést jen tehdy, když ho zdroj
  opravdu obsahuje. Nesmí ho nahradit organizačním pracovištěm
  `pracoviste` ani charakteristikou pracoviště
  `charakteristika_pracoviste`.
- Chybějící čas nebo místo vzniku úrazu nesmí odhadnout ani doplnit
  z jiného pole.
- Nesmí převádět staré kódy zdrojů a příčin na současné číselníky.
- U zdroje a příčiny má zachovat původní hodnotu a název použité
  klasifikace.
- Nesmí doplnit osobní ani identifikační údaje.
- Nesmí opravovat neplatné údaje odhadem. Nejasný údaj má vynechat
  a vypsat zvlášť.
- Údaj `dpn_delsi_nez_3` má uvést jen tehdy, když ho zdroj opravdu
  obsahuje. Z pouhého DPN `Ano` ho nesmí odvodit. Při DPN `Ano`,
  potvrzeném `dpn_delsi_nez_3` = `Ano` a neznámé délce má délku
  ponechat prázdnou a nesmí vymyslet počet dnů.

## Po převodu

1. Zkontrolujte, že ve výsledku nejsou osobní údaje.
2. Zkontrolujte, že chybějící hodnoty nejsou nahrazené nulou, že
   nevznikla vymyšlená data, časy ani místa úrazů a že čas vzniku
   úrazu není zaměněn s dobou od začátku směny.
3. Soubor uložte jako UTF-8 JSON.
4. V Manažeru spusťte náhled validace. Manažer data znovu neopraví.
   Chyby je potřeba opravit ve zdroji nebo v připraveném JSON a náhled
   zopakovat.
