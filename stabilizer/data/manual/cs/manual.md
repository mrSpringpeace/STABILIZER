# STABILIZER – manuál

STABILIZER posuzuje stabilitu tenkostěnných kovových dílů: kdy se díl začne boulit a jestli unese početní zatížení.
Rozměry jsou v milimetrech, síly v newtonech a napětí v MPa. Tlak je kladný.

Výsledky před použitím ověřte nezávislým výpočtem.

## První posouzení

![Okno programu](window.png)

Vlevo je zadání, uprostřed výkres a výpočtový list, vpravo výsledky.

1. Zadejte rozměry dílu, vyberte materiál a podepření okrajů.
2. Do tabulky *Zatížení* zapište zatěžovací stavy.
3. V části *Kdy se díl smí boulit* zvolte zatížení, do kterého se boulit nesmí, a zapište důvod.
4. Vpravo je nejmenší RF, stavy a kontroly. Vybranou kontrolu ukáže celou karta *Výpočtový list*.

Hotová zadání otevře *Soubor → Příklady*.

## Díly

Jedno zadání může mít víc dílů. Seznam dílů ukazuje u každého stav a nejmenší RF. Tlačítko *Kopie* založí stejný díl
k úpravě. Zadání, jestli jsou zatížení početní nebo provozní, součinitel bezpečnosti a požadované RF platí pro všechny
díly společně.

Desetinná čárka i tečka fungují stejně. Změnu potvrdí Enter nebo opuštění pole, Esc ji zruší.

## Čtyři stavy výsledku

| Stav | Význam |
|---|---|
| vyhovuje | RF není menší než požadované |
| nevyhovuje | RF je menší než požadované |
| mimo platnost metody | zadání je za mezemi, ve kterých metoda platí |
| neposouzeno | kontrola se dílu týká, ale program ji nespočítal; důvod je pod výsledky |

Díl je zelený, jen když je posouzené všechno, co se ho týká.

RF je číslo, kterým se vynásobí celé zatížení, aby nastal mezní stav. Zaokrouhluje se vždy dolů. U kombinace zatížení
to není převrácená hodnota součtu poměrů.

## Kdy se díl smí boulit

Boulení plechu nemusí znamenat porušení. Program proto sleduje dvě věci zvlášť:

| Mezní stav | Porovnává se s |
|---|---|
| Počátek boulení | zatížením, které zvolíte |
| Konečné porušení | početním zatížením |

Program žádné zatížení sám nevolí. Dokud ho nezvolíte, je počátek boulení neposouzený. Důvod, který zapíšete, je
i v protokolu.

Když se díl vyboulí dřív než při početním zatížení, je potřeba posoudit i jeho únosnost po vyboulení.

## Zatěžovací stavy

Tabulku jde vložit z Excelu přes `Ctrl+V`: název stavu a sloupce zatížení ve stejném pořadí jako v programu. Se
záhlavím můžou být sloupce v jiném pořadí a některé můžou chybět. Vložené stavy nahradí ty původní. Čísla musí být bez
oddělovače tisíců; když některý řádek nejde přečíst, nevloží se nic.

## Rovná deska

Obdélník a × b s tloušťkou t. Každý okraj může být kloubový, vetknutý nebo volný. Vetknutí volte, jen když okraj
opravdu drží natočení; plech přinýtovaný k tenké výztuze je blíž kloubu.

| Zatížení | Význam |
|---|---|
| Nx | tlak ve směru x |
| Nb | ohyb v rovině, hodnota na okraji; kladná tlačí horní okraj |
| Ny | tlak ve směru y |
| Nxy | smyk |

Zatížení se zadává jako tok v N/mm, nebo jako napětí v MPa. Přepnutí čísla přepočte.

Součinitel boulení počítá program přímo Ritzovou metodou pro zadané okraje a poměr stran. Kde existuje vzorec z knihy,
je v listu vedle. Když se liší o víc než 8 %, výsledek se nepřijme.

U kombinace zatížení se počítají všechny složky najednou. V pružné oblasti tento výpočet rozhoduje. Jakmile plasticita
sníží napětí o víc než 5 %, rozhoduje přísnější z něj a z interakční rovnice.

Výkres ukazuje tvar vyboulení. Jeho velikost výpočet neurčuje.

## Materiál, plasticita a plátování

Knihovna má hodnoty z MIL-HDBK-5J s číslem tabulky. Příručka je zrušená a nahrazená MMPDS, pro průkaz použijte platné
hodnoty. Vlastní materiál vznikne tlačítkem *Upravit kopii*.

Exponent n popisuje tvar křivky napětí a přetvoření v tlaku. Je to typická, ne zaručená hodnota. Kde ho příručka
neuvádí, je v knihovně n = 20 a otazník. Když na něm výsledek závisí, list ukáže, co udělá jeho změna.

Napětí nad mezí úměrnosti se snižuje podle Niua, rov. 11.2.7 pro tlak a 11.2.8 pro smyk. Modul pružnosti je všude
z tahu, je asi o 2 % nižší než v tlaku.

U plátovaného plechu se pro boulení bere tloušťka zmenšená podle Niua, obr. 11.2.6, a mez kluzu samotného jádra.
Statická pevnost se počítá na skutečné tloušťce s hodnotami plátovaného plechu.

## Výpočtový list

![Výpočtový list](sheet.png)

Každý krok má vzorec, dosazení, výsledek a zdroj. Číslo v listu vzniká vyhodnocením stejného vzorce, který je napsaný
vedle, takže list a výpočet se nemůžou rozejít.

## Protokol a soubory

*Soubor → Uložit protokol* zapíše PDF, Word nebo HTML. Obsahuje zadání, výkres, všechny kontroly a výpočtové listy
stavů, kde každá kontrola vychází nejhůř.

Zadání se ukládá do souboru `.stab`, což je čitelný text ve formátu JSON.

## Klávesové zkratky

| Klávesa | Akce |
|---|---|
| `Ctrl+N`, `Ctrl+O`, `Ctrl+S` | nové, otevřít, uložit |
| `Ctrl+Z`, `Ctrl+Y` | zpět, znovu |
| `Ctrl+D` | přidat stav |
| `Ctrl+K` | materiály |
| `Ctrl+R`, `Ctrl+P` | uložit a tisknout protokol |
| `F1` | manuál |

## Zdroje

- M. C. Y. Niu, *Airframe Stress Analysis and Sizing*, kap. 11
- G. Gerard, H. Becker, *Handbook of Structural Stability, Part I*, NACA TN 3781
- S. P. Timoshenko, J. M. Gere, *Theory of Elastic Stability*
- MIL-HDBK-5J, 2003
