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

Díl je zelený, jen když vyhovují všechny kontroly, které program pro tento druh dílu má. Co program ze zadání nepozná,
je v kapitole *Meze výpočtu* a v protokolu pod nadpisem *Co výpočet předpokládá*.

Když posouzení není úplné, je RF u výsledku jen nejmenší ze spočítaných. Chybějící kontrola může vyjít hůř.

RF je číslo, kterým se vynásobí celé zatížení, aby nastal mezní stav; jen přetlak na zakřivené desce je v boulení a mezi nýty
stálý. Zaokrouhluje se vždy dolů. U kombinace zatížení
to není převrácená hodnota součtu poměrů.

## Kdy se díl smí boulit

Boulení plechu nemusí znamenat porušení. Program proto sleduje dvě věci zvlášť:

| Mezní stav | Porovnává se s |
|---|---|
| Počátek boulení | zatížením, které zvolíte |
| Konečné porušení | početním zatížením |

Program žádné zatížení sám nevolí. Dokud ho nezvolíte, je počátek boulení neposouzený. Důvod, který zapíšete, je
i v protokolu.

Když se díl vyboulí dřív než při početním zatížení (u požadovaného RF nad 1 při jeho násobku), je potřeba posoudit i jeho únosnost po vyboulení.

## Zatěžovací stavy

Tabulku jde vložit z Excelu přes `Ctrl+V`: název stavu a sloupce zatížení ve stejném pořadí jako v programu. Se
záhlavím můžou být sloupce v jiném pořadí a některé můžou chybět. Vložené stavy nahradí ty původní. Čísla musí být bez
oddělovače tisíců; když některý řádek nejde přečíst, nevloží se nic. U desky potřebuje pět čísel záhlaví,
protože může jít o název a čtyři zatížení i o pět zatížení s přetlakem. Sloupec čísel s neznámým záhlavím program odmítne, aby
se překlep v označení zatížení nevzal za název stavu. Odmítne i řádky s prázdným sloupcem na konci, když není jasné, co je
název a co zatížení.

## Deska

Obdélník a × b s tloušťkou t. Každý okraj může být kloubový, vetknutý, volný nebo držený výztuhou. Vetknutí volte, jen když okraj
opravdu drží natočení; plech přinýtovaný k tenké výztuze je blíž kloubu.

| Zatížení | Význam |
|---|---|
| Nx | tlak ve směru x |
| Nb | ohyb v rovině, hodnota na okraji; kladná tlačí horní okraj |
| Ny | tlak ve směru y |
| Nxy | smyk |
| p | přetlak na vydutou stranu v kPa, jen u zakřivené desky |

Zatížení se zadává jako tok v N/mm, nebo jako napětí v MPa. Přepnutí čísla přepočte.

Součinitel boulení počítá program přímo Ritzovou metodou pro zadané okraje a poměr stran. Kde existuje vzorec z knihy,
je v listu vedle. Když se liší o víc než 8 %, výsledek se nepřijme.

U kombinace zatížení se počítají všechny složky najednou. V pružné oblasti tento výpočet rozhoduje. Jakmile plasticita
sníží napětí o víc než 5 %, rozhoduje přísnější z něj a z interakční rovnice. U tří a více složek se porovnává každá dvojice,
pro kterou rovnice existuje.

Výkres ukazuje tvar vyboulení. Jeho velikost výpočet neurčuje.

### Okraj s výztuhou

Volba *výztuha* je mezi kloubem a vetknutím. Výztuha drží okraj rovný a natočení mu brání jen svou tuhostí v kroucení.
Zadávají se dvě hodnoty, zvlášť pro výztuhy ve směru x a y:

| Hodnota | Význam |
|---|---|
| J | moment tuhosti v kroucení; je ve výpočtovém listu dílu *Profil* se stejným průřezem |
| Ip | polární moment průřezu k čáře styku s plechem, Ip = Iy + Iz + A·e², e je vzdálenost těžiště od této čáry |

Ip je potřeba u tlačené výztuhy: vlastní tlak ji v kroucení zeslabuje. Když by se tím zkroutila dřív, než se vyboulí
plech, okraj neudrží a výsledek je mimo platnost metody.

Zaškrtnuté *Za výztuhou pokračuje další pole* počítá s polovinou tuhosti výztuhy, protože druhou polovinu potřebuje
sousední pole. V listu jsou pro srovnání i součinitele s kloubem a s vetknutím.

Výpočet předpokládá, že se výztuha natáčí s plechem jako tuhý celek. Poddajnost příruby a nýtů okraj změkčí, tuhost
v deplanaci ho naopak zpevní; ani jedno se nezapočítává. Shoda s přesným řešením je ověřená, zkoušku s udanými rozměry
výztuh podklady neobsahují.

### Zakřivená deska

Poloměr R udělá z desky část válce: směr x je rovný, šířka b se měří po oblouku. Zakřivení zvyšuje napětí při
vyboulení, ale skutečný plech není přesný válec a v tlaku se vyboulí náhle a mnohem dřív, než říká teorie. Program proto
přínos zakřivení v tlaku snižuje podle NASA SP-8007 a ve smyku na průměr zkoušek z NACA TN 3783. V tlaku vychází
výsledek pod nejnižšími zkušebními body odečtenými z grafů této zprávy, a proto i hluboko pod běžnými návrhovými křivkami:
v příkladu z Bruhna, str. C9.7, asi na polovině.

Ohyb v rovině se bere jako stejnoměrný tlak s hodnotou na více namáhaném okraji. Tah se jako pomoc
nezapočítává. Vyjde-li tak deska hůř než rovná, počítá se jako rovná, protože zakřivení ji nezeslabí. Jako rovná se počítá
i u tlaku ve směru y a pro R/t nad 1500. Všechny okraje musí být podepřené.

#### Přetlak

Přetlak p na vydutou stranu desku po obvodu napíná a její vyboulení oddálí. Program počítá, kolikrát je větší než vnější
tlak, při kterém by se vyboulil celý válec se stejným poloměrem, tloušťkou a délkou a (Rp), a kritické napětí v tlaku i ve
smyku násobí √(1 + Rp) podle NACA TN 3783. Zkoušky této zprávy, 58 v tlaku a 70 ve smyku, leží v průměru na rovnici,
nejhorší o 16 % pod ní. Přínos proto omezují tři meze:

- Rp se započítá nejvýš 5; u vyšších přetlaků zkoušky ve smyku rovnici nedosahují,
- součinitel nevzroste víc než v řešení Donnellovy rovnice s tahem po obvodu, rozhoduje to hlavně u dlouhých polí,
- v tlaku se vliv nepřesnosti tvaru zmenší nejvýš podle NASA SP-8007. To je dolní mez zkoušek celých válců a na pole potahu
  je tu přenesená jako další omezení, zkouškami panelů ověřená není.

Tlak a smyk najednou s přetlakem podklady neřeší. Program použije stejnou rovnici jako bez přetlaku se zvýšenými kritickými
napětími; ve všech porovnaných případech vyšla pod výpočtem dokonalé skořepiny s týmž přetlakem. Zkoušky k tomu nejsou.

Výztuhu v okraji přetlak nepodepře. Zkroutí-li se vlastním tlakem dřív, než se vyboulí plech s přetlakem, je kritické toto
napětí a list to řekne.

Přetlak ale také namáhá materiál. Tah po obvodu s tlakem ve směru x sčítá srovnávací napětí, a proto od určité výše únosnost
v boulení i mezi nýty zase klesá.

Při zadávání dejte pozor na tohle:

- **Zadejte zvlášť stav bez přetlaku, s nejmenším a s nejvyšším přetlakem.** Rozhodnout může kterýkoli.
- **Přetlak zadejte stejně jako ostatní zatížení, provozní k provoznímu a početní k početnímu.** Program ho převede na
  zatížení, při kterém kontrolu dělá: u boulení na to, do kterého se deska nesmí boulit, mezi nýty na početní. Na
  početní se převádí i pro otázku, zda je potřeba posoudit únosnost po vyboulení. Dokud mez boulení nezvolíte, platí zadaný.
- V boulení je takto převedený přetlak stálý a RF násobí jen ostatní zatížení. V pevnosti se násobí i tah po obvodu a rozhoduje horší
  z výsledků s ním a bez něj.
- Tah po obvodu p·R/t program přičte sám, do Ny ho nezadávejte.
- Podélný tah od přetlaku na čela trupu program nezná. Pro boulení ho od tlaku Nx neodečítejte, jinak RF nebude násobek
  zatížení. U taženého potahu ho pro pevnost naopak k tahu přičtěte.
- Okraje x = 0 a x = a musí být přepážky, které drží kruhový tvar, a plech musí po obvodu pokračovat, aby tah po obvodu
  měl kdo nést.

Únosnost po vyboulení s přetlakem program neposuzuje.

### Nýty v okrajích

Když jsou dolní a horní okraj přinýtované, zadejte typ hlavy a rozteč. Program zkontroluje, že se plech v tlaku
nevyboulí mezi dvěma nýty. Zapuštěná hlava plech drží mnohem hůř než univerzální a potřebuje poloviční rozteč.

## Profil

Tenkostěnný prut délky L: U, Z, L, T, I, klobouk, obdélníková trubka nebo vlastní průřez. Zadávají se vnější rozměry
z výkresu, výpočet pracuje se střednicemi stěn a zaoblení rohů zanedbává. Vlastní průřez je tabulka stěn se
souřadnicemi konců ve střednicích; jde ji vložit z Excelu. Průřez z nabídky přepnutím na *vlastní* převezme stěny.
Rohy kreslete ostré: zaoblení zadané krátkými stěnami zúží rovné stěny a RF může vyjít asi o desetinu vyšší.

| Zatížení | Význam |
|---|---|
| N | osová síla v těžišti, tlak kladně |
| My | ohyb k vodorovné ose y, kladný tlačí horní vlákna |
| Mz | ohyb k svislé ose z, kladný tlačí pravá vlákna |

Momenty se berou stálé po celé délce, což je na bezpečné straně.

**Síla mimo těžiště je i moment.** Program ho sám nepozná, zadejte sílu krát vzdálenost od těžiště jako My nebo Mz. Záleží i na
milimetrech: profilu U 50 × 25 × 1,6 mm dlouhému 600 mm sníží posun síly o 3 mm rezervu ve vzpěru na polovinu. Posouvající síly
program u profilu neposuzuje.

| Kontrola | Co hlídá |
|---|---|
| Boulení průřezu | první vlny na stěnách nebo distorzi, kdy se pásnice vychýlí i s lemem; u tlaku s ohybem i s růstem průhybu |
| Crippling | zhroucení krátkého prutu po vyboulení stěn |
| Vzpěr | vybočení ohybem, zkrutem i obojím najednou, klopení |
| Vzpěr prohnutého prutu | totéž, když je zadané prohnutí osy |
| Tah prohnutého prutu | tah na vypuklé straně, kde se k síle přidá ohyb; jen s prohnutím |
| Pevnost průřezu | kluz a pevnost materiálu |

Boulení celého průřezu počítá metoda konečných pásů. Klouby v rozích, které předpokládají ruční vzorce, by u profilů
s lemy distorzi neodhalily; list nejslabší samostatnou stěnu ukazuje pro srovnání. U průřezů L a T, jejichž stěny
vycházejí z jednoho bodu, se počítá po stěnách.

Crippling je vážený průměr únosných napětí stěn podle Niua, obr. 10.7.10. Proti 14 zkouškám z NACA TN 3784 vychází
průměrně o 7 % níž. Lem, který je na podepření pásnice moc úzký (obr. 10.7.5), se jako podpora nepočítá. Pro ohyb kniha
obecnou metodu nemá; program přepočte šířku stěny podle průběhu napětí a váží tlakovou silou. Proti grafu zkoušek
ohýbaných U profilů je to o 7 až 30 % níž.

Vzpěr počítá ohyb k oběma osám a zkrut najednou. U otevřených profilů bývá zkrut rozhodující a samotný Eulerův vzorec
je nebezpečný. Do poloviny napětí při cripplingu platí pružné řešení, nad ní Johnsonova parabola. U síly s momentem se
poměry sčítají a ohyb se zvětší o přírůstek průhybu.

Součinitel c vyjadřuje uložení konců: vzpěrná délka je L/√c. Pro kloub je c = 1.

### Prohnutý prut a citlivost

Skutečný prut není úplně rovný. *Prohnutí* je největší odchylka osy od spojnice konců, změřená nebo dovolená výkresem; když je
c menší než 1, je to vychýlení volného konce. Přibude kontrola *Vzpěr prohnutého prutu*: síla prut ohýbá a průhyb roste, jak se blíží
únosnosti rovného prutu. I počátek boulení proto u něj nevyjde výš než tato únosnost. Bere se nejhorší směr prohnutí. Ohyb od prohnutí se počítá i do
boulení průřezu a do tahu na vypuklé straně. Bez prohnutí vychází přesně rovný prut. U síly
s momentem rozhoduje nižší ze dvou postupů, a malé prohnutí proto výsledek nemusí změnit.

Kontrolu jsme porovnali s nezávislým výpočtem po vláknech s pracovním diagramem materiálu: průřezy I, U, Z a L, prohnutí L/1000 až L/300.
Pro n od 10 vyšly štíhlé pruty nejvýš o 9 % výš, krátké až o polovinu níž. Pro měkký materiál s n = 5 to bylo až o 17 % výš. Platí to pro vybočení ohybem; zkrut výpočet po vláknech
nevidí. Zkoušky prohnutých prutů mezi podklady nejsou.

Když prohnutí nezadáte, list vzpěru ukáže, jak by RF ve vzpěru vyšlo s odchylkou L/1000 a L/500. Při c nad 1 ukáže i RF bez vetknutí. Když by
prohnutí L/1000 nebo chybějící vetknutí změnily vyhovující výsledek na nevyhovující, program na to upozorní pod výsledky a v protokolu.

## Stojina s otvory

Stojina výšky h zatížená smykovým tokem q. Otvory jsou v řadě s roztečí b, nebo je jeden v poli délky b mezi dvěma
výztuhami. Výška h se měří mezi řadami nýtů, u ohýbaných pásnic mezi jejich těžišti.

| Otvor | Počátek boulení | Únosnost |
|---|---|---|
| kruhový s lemem 45° | konečné prvky nebo zkoušky NACA | Niu, kap. 13.2, plech 2024 a 7075-T6 |
| kruhový s prolisem | konečné prvky | zkoušky NACA, plech 2024 |
| kruhový, podlouhlý, obdélníkový bez lemu | konečné prvky | jen do počátku boulení |

Metoda pro lemy a prolisy platí jen v rozsahu zkoušek. Mimo něj program napíše, která hodnota nevyhovuje, a únosnost
neposoudí. Lem musí mít šířku podle Niua, obr. 13.2.2; list ji uvádí.

Boulení počítá metoda konečných prvků na stojině s holým otvorem. Lem ani prolis nezapočítává, takže skutečné boulení
přijde později: ve všech 18 zkouškách NACA WR L-323 bylo výš. Pro stojinu bez lemu, která se vyboulí dřív než při
početním zatížení, nejsou podklady a únosnost zůstane neposouzená.

Pevnost oslabených průřezů bere sloupek mezi otvory a pás nad otvorem jako krátké nosníky se smykem a ohybem. Při
provozním zatížení nesmí dojít ke kluzu, při početním se průřez může celý zplastizovat. Pás nad otvorem se počítá bez
pomoci pásnice.

Výpočet platí pro stojinu, kde ohyb nosníku nesou pásnice. Ohyb, který stojina s pásnicemi sdílí, tu nezadáte; stojina se
pak vyboulí dřív. Velké otvory v silně ohýbaném nosníku snižují únosnost víc,
takový případ je potřeba ověřit zkouškou. List uvádí i špičku napětí u okraje otvoru pro posouzení únavy; u rohů
s malým zaoblením bývá ve skutečnosti ještě vyšší. Místní kluz v této špičce program nehlásí, pevnost posuzuje celé oslabené
průřezy.

## Stojina s výztuhami

Plná stojina nosníku mezi dvěma pásnicemi, rozdělená svislými výztuhami, zatížená smykovým tokem q a ohybovým momentem
nosníku M. Po vyboulení se stojina
neporuší: smyk dál přenáší šikmý tah v plechu, který stlačuje výztuhy a pásnice. Součinitel k říká, jak velký díl smyku už
nese tah; 0 je čistý smyk a 1 čistý tah. Výpočet jde podle NACA TN 2661, ze které vychází i Niu, kap. 12.4.

| Kontrola | Co hlídá | Podklad |
|---|---|---|
| Boulení stojiny | první vlny mezi výztuhami | NACA TN 2661, kap. 4.2 |
| Pevnost stojiny | největší smykové napětí v řadě nýtů, kluz při provozním zatížení | NACA TN 2661, kap. 4 |
| Zborcení výztuhy vlnami stojiny | vlny plechu ohýbají patu výztuhy | NACA TN 2661, rov. 36 a 37 |
| Vzpěr výztuhy | vybočení výztuhy mezi pásnicemi | NACA TN 2661, rov. 35 a 38 |
| Nýty | stojina v pásnicích, konec výztuhy, tah a střih nýtů výztuhy | NACA TN 2661, kap. 4 |
| Pásnice | ohyb nosníku, tlak od diagonálního tahu a místní ohyb mezi výztuhami | Niu, kap. 12.4 |
| Konec stojiny | krajní výztuhu nebo krajní pole, za které vyboulený plech táhne | Niu, kap. 12.6 |
| Vyboulení stojiny i s výztuhami | místo diagonálního tahu, když jsou výztuhy příliš poddajné | vlastní číslo |

Napětí po vyboulení roste jinak než zatížení. RF je proto násobek zatížení, při kterém se napětí rovná dovolenému, a program
ho hledá opakovaným výpočtem. Nevyboulí-li se stojina do početního zatížení, sahá rezerva za vyboulení, jen když je zadané
a posouzené všechno, co po něm rozhoduje. Jinak končí na zatížení při vyboulení. Stejně se počítá smyk vyztuženého panelu.

Bez únosností nýtů zůstane kontrola nýtů neposouzená a program napíše, kolik musí nýty unést. U výztuh z obou stran nýty
drží dvojici pohromadě; slabé nýty snižují i únosnost ve vzpěru, ale jen když zadáte jejich únosnost ve střihu.

Zkoušky pokrývají slitiny 2024-T3 a 7075-T6, nýty s vyčnívající hlavou, výztuhy blíž než výška stojiny a patu výztuhy
nejméně 0,6 tloušťky stojiny. Mimo tento rozsah program únosnost neposoudí a napíše proč. Má-li výztuha jinou slitinu než
stojina, bere se pro zborcení výztuhy nižší ze dvou zkušebních konstant, protože zkoušky takovou dvojici neměly.

Vlny vybouleného plechu odtahují plech od výztuhy silou, která na zatížení nezávisí. Když ji nýty neunesou, plech se nesmí
vyboulit a RF končí na zatížení při vyboulení. Když ji unesou, RF neomezuje a může být i nad 99. Není to rezerva nýtu, tu
ukazuje v listu poměr únosnosti a požadavku.

Dokud se stojina nevyboulí, ohýbá se s nosníkem. Počátek boulení proto počítá se smykem i s ohybem, okraje pro ohyb bere
jako klouby. Po vyboulení ohyb převezmou pásnice. Ve vysokém nosníku s tenkou stojinou a velkým momentem rozhoduje ohyb:
stojina 360 × 1 mm se při 4 N/mm a 30 kN·m vyboulí už při 0,11násobku zatížení, bez momentu až při 1,8násobku.

Ohyb nosníku při konečném porušení nesou v tomto výpočtu jen pásnice. Napětí při cripplingu a průřezový modul pásnice se zadávají; crippling
spočítá třeba díl *Profil* se stejným průřezem. Dokud chybí, zůstane pásnice neposouzená a program napíše, kolik nese.
Moment zadávejte největší v posuzovaném místě, na znaménku nezáleží. Vybočení pásnice do strany a díry pro nýty výpočet
nezahrnuje.

Na konci nosníku nemá šikmý tah plechu protiváhu a táhne krajní výztuhu dovnitř. V části *Konec stojiny* proto vyberte:

- *tento díl na konci není*, když za posledním polem stojina pokračuje,
- *jedna krajní výztuha*, která nese ohyb i osový tlak sama; bývá výrazně silnější než ostatní,
- *krajní pole, které se nevyboulí*, tedy užší nebo zesílené pole, které s krajní výztuhou tvoří krátký nosník.

Tah plechu zvyšuje v krajním poli smyk u jedné z pásnic. Niu ověřuje tloušťku u této pásnice jen na smyk při vyboulení
celého pole; program počítá s celým zvýšeným smykem, a je proto přísnější. Započítá i tlak v krajní výztuze, který kniha
zanedbává.

### Otvory mezi výztuhami

V části *Otvory mezi výztuhami* vyberte kruhový otvor uprostřed každého pole. Otvor boulení urychlí. Program ho počítá metodou
konečných prvků bez pomoci lemu a stejně snížené zatížení při vyboulení použije i pro výztuhy, nýty a pásnice.

| Kontrola | Co hlídá | Podklad |
|---|---|---|
| Únosnost stojiny s otvory | zhroucení stojiny s lemovanými otvory | Niu, kap. 13.3 |
| Pevnost oslabených průřezů | smyk a ohyb plechu mezi otvory a nad nimi | Niu, rov. 13.2.3 a 13.2.4, ohyb navíc |
| Tuhost výztuhy u otvorů | nejmenší moment setrvačnosti výztuhy | Niu, rov. 13.3.3 |
| Prstenec kolem otvoru | prstenec, oslabený průřez a nýty prstence | Niu, kap. 13.4 |

*Kruhový s lemem 45°* platí pro plechy 2024 a 7075-T6, výztuhy L, Z nebo U z jedné strany a otvor 0,3 až 0,7 výšky pole.
Kniha neuvádí zkoušky, ze kterých její graf vznikl. Při velkých otvorech a husté rozteči graf slibuje víc, než unese zbylý
plech; rozhodne pak kontrola oslabených průřezů.

*Kruhový s prstencem* počítá stojinu jako plnou s diagonálním tahem a prstenec podle grafu z knihy. Prstenec je z jedné strany
a ze stejného materiálu, otvor má nejvýš polovinu výšky stojiny a prstenec šířku aspoň 0,35 průměru otvoru. Bez únosnosti
nýtů prstence zůstane kontrola neposouzená a program napíše, kolik musí unést.

Otvory bez lemu a bez prstence, jiné tvary a otvor jen v jednom poli program mezi výztuhami neposuzuje. Pro otvory ve stojině,
která se nemá vyboulit, použijte díl *Stojina s otvory*.

### Opakované zatížení

Při opakovaném zatížení doporučuje Niu kvůli únavě nejvýš pětinásobek zatížení při vyboulení.

## Vyztužený panel

Potah s rovnoběžnými výztuhami v tlaku podél výztuh, ve smyku a s tlakem vzduchu na potah. Zatížení Nx je na jednotku
šířky panelu, Nxy je smykový tok v potahu a p tlak na jeho vnější stranu; sání má záporné znaménko. Výztuha stojí patou na
potahu; pata je vždy dole, průřez T se proto otočí pásnicí k potahu. U vlastního průřezu jsou patou nejnižší vodorovné
stěny.

| Kontrola | Co hlídá | Podklad |
|---|---|---|
| Boulení potahu | první vlny mezi řadami nýtů, okraje jako klouby | Niu, kap. 11.3 |
| Boulení výztuhy | stěny výztuhy a její klopení kolem řady nýtů | metoda konečných pásů |
| Vzpěr panelu | zhroucení výztuhy s potahem, který po vyboulení ještě nese | Niu, kap. 14; NACA TN 3785 |
| Boulení mezi nýty | plech mezi dvěma nýty jedné řady | Niu, kap. 14.3 |
| Zvlnění potahu | potah se zvlní i s patou výztuhy a táhne za nýty | NACA TN 3785 |
| Ohyb tlakem na potah | tlak nebo tah v potahu a na konci výztuhy, uprostřed a nad žebrem | Niu, kap. 14.4 |
| Smyk panelu | společný tlak a smyk, i vyboulení celého panelu mezi žebry | Niu, kap. 11.5; vlastní číslo |
| Potah s diagonálním tahem | pevnost potahu po vyboulení smykem | NACA TN 2661, kap. 9; Niu, kap. 12.5 |
| Nýty při diagonálním tahu | tah v nýtech od vln potahu | NACA TN 2661, rov. 42 |
| Nýty při sání | tah v nýtech od sání na potah, i bez tlaku podél výztuh | rovnováha |
| Stabilita vyztuženého válce | ztráta stability celého trupu ve smyku, jen u zakřiveného potahu | NACA TN 2661, obr. 34 |

Po vyboulení nese potah jen u řad nýtů. Nosná šířka závisí na napětí a napětí na nosné šířce, program obojí řeší
společně a nosný potah ve výkresu zvýrazní.

Niu na str. 633 až 638 počítá tentýž panel dvěma postupy a výsledky se liší o 21 %. Program rozhoduje podle nižšího, který
zahrnuje crippling výztuhy; druhý uvádí v listu jen pro srovnání. U výztuh U, Z a klobouk navíc únosnost omezí
vzorcem ze zkoušek krátkých panelů. Tvar pozná podle stěn, takže platí i pro výztuhu zadanou jako vlastní průřez.

Výztuha s jednou řadou nýtů se může klopit kolem této řady. Brání jí v tom potah, který se musí mezi výztuhami ohnout.
Program počítá jen s polovinou ohybové tuhosti pole, protože vyboulený potah je poddajnější, a u nýtů s roztečí nad polovinu
rozteče výztuh ještě s menší. List uvádí i únosnost bez klopení, aby bylo vidět, kolik to dělá.

Zkoušky plochých panelů s výztuhami Z (NACA TN 2435) pokrývají nýty s roztečí tři průměry. Dokud je výztuha nižší než
0,85 rozteče výztuh, dává výpočet 0,6 až 1,13násobek naměřené únosnosti: u krátkých panelů je opatrný, u dlouhých, kde
rozhoduje vzpěr, vychází většinou o 5 až 10 % výš. Počítejte proto u dlouhých panelů s rezervou aspoň 15 %.
**Vysoké výztuhy blízko sebe** program označí upozorněním. Úzký panel s volnými bočními okraji se může zkroutit jako celek a
ve zkouškách pak nesl až o 30 % méně, než program vypočte. Panel, jehož boční okraje drží nosník nebo další potah, se takhle
nezkroutí.

Stojina výztuhy jsou všechny stěny, po kterých se od paty stoupá. Mírnější stěna mezi dvěma stoupajícími je prolomení téže
stojiny, dokud měří nejvýš třetinu jejich celkové délky. Delší se bere jako pásnice, u které stojina končí.

**U vlastního průřezu si vždy přečtěte žluté pole pod výsledky.** Co je stojina a co pata, může program ze souřadnic poznat
jen odhadem. Proto tam vypíše výšku a tloušťku stojiny, šířku paty a vzdálenost nýtů, které našel, a jestli výztuhu bere
jako tvar ze zkoušek krátkých panelů. Porovnejte je s výkresem. Když nesedí, kontroly zvlnění potahu a vzpěru panelu
nepoužívejte. Stejný text je v protokolech i v Excelu.

Zvlnění potahu potřebuje únosnost jednoho nýtu v tahu. Dokud ji nezadáte, zůstane kontrola neposouzená a program
napíše, kolik nýt musí unést.

Tlak na potah ohýbá výztuhu s potahem mezi žebry a osová síla ohyb zvětšuje, takže rezerva neklesá úměrně zatížení. RF
je násobek, kterým se zvětší všechna zatížení najednou, tedy i tlak vzduchu. Uložení pro tento ohyb se zadává zvlášť: Niu
doporučuje cm = 2 pro moment uprostřed a cs = 3,5 pro moment nad žebrem. Kladný tlak uprostřed stlačuje potah a nad žebrem
volný konec výztuhy, sání naopak. Ohyb v potahu se počítá i do pevnosti se smykem. Kloub nad žebrem
ohyb nemá, osová síla tam ale působí celá.

Vyboulí-li se potah dřív než při početním zatížení, přenáší smyk diagonální tah stejně jako u stojiny s výztuhami. Výztuha
pak nese tlak panelu i tlak od diagonálního tahu a jejich využití se sčítají. Smyk také zúží potah, který pomáhá nést tlak.
Vyboulí-li se tlakem a smykem dřív celý panel, diagonální tah nevznikne a RF tím končí. Program potřebuje plochu pásnice
žebra; když na ní záleží a chybí, zůstane kontrola neposouzená. Žebro samo neposuzuje, tlak v jeho pásnici uvádí list *Smyk panelu*. Metoda platí pro
slitiny 2024-T3 a 7075-T6 a nýty s vyčnívající hlavou. Pro různé slitiny a slabé nýty platí totéž co u stojiny s výztuhami.

### Zakřivený potah trupu

Vyplníte-li *Poloměr zakřivení R*, je potah část válce a výztuhy běží uvnitř podél jeho osy. Místo pásnice žebra se zadává
plocha celé přepážky. Oproti rovnému potahu se změní toto:

- Potah se vyboulí později. Přínos zakřivení program snižuje stejně jako u zakřivené desky a nad R/t = 1500 ho nezapočítává.
- Diagonální tah se vyvíjí rychleji a je plošší, výztuhy proto dostanou víc tlaku a přepážky méně.
- Potah táhne výztuhy dovnitř a ohýbá je. Napětí od tohoto ohybu se přičítá a zvětšuje ho osová síla.
- Přibude kontrola *Stabilita vyztuženého válce* podle zkoušek v krutu, NACA TN 2661, obr. 34. Potřebuje poloměr setrvačnosti
  přepážky s potahem šířky L. Dokud ho nezadáte, program napíše, kolik musí být.

Přepážka přinýtovaná k potahu drží i jeho okraj. *Plovoucí* přepážka leží jen na výztuhách: potah se vyboulí dřív a přepážku
ohýbají síly od výztuh. Tlak ve výztuze je pak po délce rovnoměrný. Průřez přepážky program neposuzuje, tlak a ohybový moment v ní uvádí list *Smyk panelu*.

Smykový tok z krutu trupu počítejte na mnohoúhelníku mezi výztuhami. Jeho plocha je menší než plocha kruhu, při dvanácti
výztuhách asi o 4,5 %.

Zkoušky pokrývají rozteč výztuh nejvýš 0,53 poloměru, tedy asi dvanáct výztuh po obvodu, a výztuhy blíž k sobě než přepážky.
Pět válců NACA s výztuhami Z v krutu, v tlaku a v jejich kombinaci se porušilo při 1,5 až 2,1násobku vypočteného zatížení.
Výpočet je tak opatrný proto, že sčítá nejnižší dovolené hodnoty, ohyb výztuhy i její klopení.

Tlak vzduchu na zakřivený potah program neposuzuje. Vliv přetlaku na vyboulení jednoho pole potahu spočtete jako zakřivenou
desku. Program nenahrazuje ani posouzení stability celého trupu v ohybu: předpokládá,
že přepážky jsou dost tuhé, aby zůstaly na místě.

### Co výpočet panelu nezahrnuje

Výpočet nezahrnuje místní ohyb potahu tlakem mezi výztuhami, excentricitu osové síly ani díry pro nýty v taženém průřezu.

## Meze výpočtu

Program počítá zadaný model. Jestli model odpovídá skutečnému dílu, musí posoudit člověk. Podle kontroly celého programu
nejčastěji svede něco z této tabulky:

| Předpoklad | Co se stane, když neplatí |
|---|---|
| Tloušťka je jeden plech | Dva volné plechy 1 mm se pružně boulí při čtvrtině zatížení plechu 2 mm, nebo dřív, když tenčí plechy víc oslabí plátování. Snýtované jsou někde mezi; tloušťky nesčítejte |
| Tloušťka je nejmenší skutečná | Rovná deska 0,95 mm místo 1 mm se pružně vyboulí při toku o 14 % nižším, tenký plátovaný plech ještě dřív |
| Prut není prohnutý víc, než je zadané | Profilu U 50 × 25 × 1,6 dlouhému 800 mm ubere prohnutí o 1/1000 délky 13 % únosnosti, o 1/500 už 22 % |
| Výztuha panelu a stojiny není z měkkého materiálu | Vzpěrná křivka je u nich bez tečného modulu. U materiálů z databáze je nejvýš o 4 % výš, u ručně zadaných s n pod 10 až o třetinu |
| Konce prutu drží podle c | Profil U dlouhý 800 mm má s c = 1, 2 a 4 rezervu 1,5, 2,4 a 3,1. Když držení není jisté, zadejte c = 1 |
| Trubka je uzavřená | Podélný šev, který smyk nepřenese, sníží tuhost v kroucení i tisíckrát |
| Zatížení je rozdělené mezi potah a výztuhy | U konce výztuhy a u spoje nese potah víc. Když nese celé zatížení sám, klesne RF boulení třeba z 1,15 na 0,67 |
| Nýty přenesou, co mají | Střih nýtů mezi výztuhou a potahem panelu se neposuzuje; nýty stojiny s otvory v pásnicích také ne, u otvorů s lemem je potřebný tok v listu |
| Do výztuh nosníku nevstupují další síly | Sílu z kování, závěsu nebo podpory přičtěte a výztuhu posuďte zvlášť |
| Diagonální tah má oporu | Spoj, výřez nebo přerušená pásnice vedle pole ji berou |
| Lem a prolis otvoru jsou podle listu | Nižší nebo prasklý lem ztratí část únosnosti změřené ve zkouškách |
| Slitina je ta, jejíž jméno má | Některé únosnosti se vybírají podle názvu; upraveným hodnotám se nepřizpůsobí, program na to upozorní |
| Díl nemá vnitřní pnutí | Ohřátí o 10 °C proti okolí, které dílu brání v roztažení, přidá duralu tlak asi 17 MPa |

Výpočet nezahrnuje únavu, opakované boulení, poškození, teplotu ani tečení materiálu. Spoje, konce výztuh, kování
a okolní konstrukci posuďte zvlášť.

Kombinace složek zatížení jsou ověřené hlavně výpočtem. Na málo zkouškách stojí panely zatížené najednou tlakem, smykem
i tlakem vzduchu, pole nosníku s velkým ohybem a diagonálním tahem a otvory vyztužené prstencem.

## Materiál, plasticita a plátování

Knihovna má hodnoty z MIL-HDBK-5J s číslem tabulky. Příručka je zrušená a nahrazená MMPDS, pro průkaz použijte platné
hodnoty. Vlastní materiál vznikne tlačítkem *Upravit kopii*.

Exponent n popisuje tvar křivky napětí a přetvoření v tlaku. Je to typická, ne zaručená hodnota. Kde ho příručka
neuvádí, je v knihovně n = 20 a otazník. Když na něm výsledek závisí, list ukáže, jak se RF změní s exponentem 1,5krát
menším a větším.

Napětí nad mezí úměrnosti se snižuje podle Niua, rov. 11.2.7 pro tlak a 11.2.8 pro smyk. Modul pružnosti je všude
z tahu, je asi o 2 % nižší než v tlaku.

U plátovaného plechu se pro boulení bere tloušťka zmenšená podle Niua, obr. 11.2.6, a mez kluzu samotného jádra. Stejně se
zmenší i tuhost plátovaných prutů a výztuh při vzpěru: plátování se poddá dřív, než prut vybočí.
Statická pevnost se počítá na skutečné tloušťce s hodnotami plátovaného plechu. Kluz při provozním zatížení hlídá srovnávací
napětí, při početním zatížení se normálová napětí skládají se smykem elipsou.

## Výpočtový list

![Výpočtový list](sheet.png)

Každý krok má vzorec, dosazení, výsledek a zdroj. Číslo v listu vzniká vyhodnocením stejného vzorce, který je napsaný
vedle, takže list a výpočet se nemůžou rozejít. Vlastní čísla, kořeny rovnic a odečty z křivek žádný krátký vzorec nemají;
list u nich uvádí jen hodnotu a postup, v Excelu mají původ *z programu*.

## Protokol a soubory

*Soubor → Uložit protokol* zapíše PDF, Word nebo HTML. Obsahuje zadání, výkres, všechny kontroly a výpočtové listy
stavů, kde každá kontrola vychází nejhůř.

Zadání se ukládá do souboru `.stab`, což je čitelný text ve formátu JSON.

## Export do Excelu

*Soubor → Uložit výpočet do Excelu* zapíše sešit se souhrnem a s výpočtovým listem každé kontroly pro stav, kde vychází
nejhůř.

| Původ hodnoty | Význam |
|---|---|
| zadáno | vstup, jde přepsat |
| vzorec | živý vzorec, Excel ho přepočítá |
| z programu | hodnota, kterou Excel neumí spočítat: součinitel z vlastního čísla, kořen rovnice, odečet z křivky |

Po změně zadání se přepočítají jen vzorce. Nad tabulkou se objeví upozornění, že hodnoty z programu a volba vzorců platí
pro původní zadání. Takový sešit ukazuje vliv změny přibližně; pro posudek zadejte změnu v programu.

## Klávesové zkratky

| Klávesa | Akce |
|---|---|
| `Ctrl+N`, `Ctrl+O`, `Ctrl+S` | nové, otevřít, uložit |
| `Ctrl+Z`, `Ctrl+Y` | zpět, znovu |
| `Ctrl+D` | přidat stav |
| `Ctrl+K` | materiály |
| `Ctrl+R`, `Ctrl+P` | uložit a tisknout protokol |
| `Ctrl+E` | uložit výpočet do Excelu |
| `F1` | manuál |

## Zdroje

- M. C. Y. Niu, *Airframe Stress Analysis and Sizing*, kap. 10 až 14
- P. Kuhn, J. P. Peterson, L. R. Levin, *A Summary of Diagonal Tension, Part I*, NACA TN 2661, 1952
- G. Gerard, H. Becker, *Handbook of Structural Stability, Part I*, NACA TN 3781
- G. Gerard, H. Becker, *Handbook of Structural Stability, Part III*, NACA TN 3783
- NASA SP-8007, *Buckling of Thin-Walled Circular Cylinders*
- G. Gerard, *Handbook of Structural Stability, Part IV*, NACA TN 3784
- G. Gerard, *Handbook of Structural Stability, Part V*, NACA TN 3785
- P. Kuhn, NACA WR L-402 a L-323, 1942
- J. P. Grosskurth a další, *Shear Buckling of Square Perforated Plates*, NASA CR-132548
- S. P. Timoshenko, J. M. Gere, *Theory of Elastic Stability*
- MIL-HDBK-5J, 2003
