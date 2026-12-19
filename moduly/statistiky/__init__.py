"""Statistiky a přehledy.

Výpočetní jádro je v ``moduly.statistiky.jadro`` a nemá vazbu na Qt,
SQLAlchemy ani na Knihu úrazů. Trvalá evidence ukládá měsíční vstupy,
metodické profily a nastavení výpočtu. Služba živé evidence jen čte
Knihu úrazů a předává jádru anonymizované údaje. Vypočtené ukazatele
ani pracovní úrazy se jako zdrojová data neukládají. Evidence nemocí
souvisejících s prací sídlí ve vlastních tabulkách a na Knihu úrazů
nenavazuje. Historická evidence pracovních úrazů je oddělená od Knihy
úrazů a ukládá jen anonymizované údaje. Import historických dat používá
verzovaný JSON a před zápisem ověří celou dávku. Společné vyhodnocení
předá živou i historickou evidenci existujícímu výpočetnímu jádru.
Uživatelské rozhraní má záložky modulu. Plně je dostupný Souhrnný přehled,
záložka Nastavení včetně metodických profilů, ročních cílů, kategorií
a historické evidence, záložka Časové analýzy, záložka Analýzy úrazovosti,
záložka Vyšetřování a opatření a záložka Nemoci související s prací.
"""
