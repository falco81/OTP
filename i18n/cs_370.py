# 1.0.370: a replication that does not go (broken, or waiting), the other node rebuilt from here,
# an upgrade that waits on a node, the data checksums of each node.
S370 = {
    "Replication broken": "Replikace je poškozená",
    "Replication waits": "Replikace čeká",
    "What PostgreSQL says": "Co říká PostgreSQL",
    "Look at the storage": "Prověřte úložiště",
    "A write lost after a clean shutdown points at a write cache: the battery of a RAID controller, or a disk array or NAS that says written before it is. The same can hurt any database on it.":
        "Zápis ztracený po čistém vypnutí ukazuje na zápisovou cache: baterii RAID řadiče, nebo diskové pole či NAS, které hlásí zapsáno dřív, než to zapsané je. Totéž může poškodit kteroukoli databázi na tom úložišti.",
    "broken - nothing comes over": "poškozená - nic nepřichází",
    "goes over": "běží",
    "does not come here": "sem nepřichází",
    "the other way does not go either": "ani opačný směr neběží",
    "Both directions were made afresh - this card turns green within a minute.":
        "Oba směry jsou založené znovu - karta do minuty zezelená.",
    "broken - rebuild this node": "poškozená - přestavte tento uzel",
    "broken - rebuild the other node": "poškozená - přestavte druhý uzel",
    "waiting for the other node": "čeká na druhý uzel",
    "Errors - what? below says what PostgreSQL said. A node that was only away goes on by itself.":
        "Co PostgreSQL hlásil, ukáže tlačítko Chyby níže. Uzel, který byl jen chvíli pryč, pokračuje sám.",
    "BROKEN: PostgreSQL on the other node cannot read its own log where this node stands - a write its storage lost. It does not go on by itself: rebuild this node from the other (Settings → High availability → Rebuild).":
        "POŠKOZENO: PostgreSQL na druhém uzlu nedokáže přečíst svůj vlastní log v místě, kde stojí tento uzel - jeho úložiště ztratilo zápis. Samo se to nespraví: přestavte tento uzel z druhého (Nastavení → Vysoká dostupnost → Přestavět).",
    "Open High availability": "Otevřít Vysokou dostupnost",
    "Nothing was changed on any node yet. Stop it below, put the cause right, and start it again.":
        "Na žádném uzlu se zatím nic nezměnilo. Zastavte upgrade níže, odstraňte příčinu a spusťte ho znovu.",
    "Data checksums": "Kontrolní součty dat",
    "With them PostgreSQL checks every page it reads against a checksum written with it, and says so when the storage changed a page under it - a lost or torn write after a power cut, a write cache that said written too early. Without them such a page is read as it is, and nothing tells.":
        "S nimi PostgreSQL u každé přečtené stránky ověří kontrolní součet zapsaný spolu s ní a ohlásí, když mu úložiště stránku změnilo - ztracený nebo napůl provedený zápis po výpadku proudu, zápisová cache, která ohlásila zapsáno příliš brzy. Bez nich se taková stránka přečte, jak je, a nic na to neupozorní.",
    "On": "Zapnuto",
    "Off": "Vypnuto",
    "not known yet": "zatím neznámo",
    "its health row says it within a few minutes once it runs this version":
        "jeho řádek stavu to řekne do pár minut poté, co poběží na této verzi",
    "each page read is checked against its checksum": "každá přečtená stránka se ověří proti svému kontrolnímu součtu",
    "a page the storage changed is read as it is, unsaid": "stránka změněná úložištěm se přečte, jak je, bez upozornění",
    "Switching them on, one node at a time": "Zapnutí, vždy jeden uzel",
    "Switching them on": "Zapnutí",
    "As root on one node": "Jako root na jednom uzlu",
    "As root on this server": "Jako root na tomto serveru",
    "It puts that node in maintenance, stops otp and PostgreSQL cleanly, writes a checksum into every page, starts both again and waits for the replication before it is back in service. The other node answers RADIUS meanwhile.":
        "Dá uzel do údržby, čistě zastaví otp a PostgreSQL, zapíše kontrolní součet do každé stránky, oba znovu spustí a počká na replikaci, než uzel vrátí do provozu. RADIUS mezitím obsluhuje druhý uzel.",
    "It stops otp and PostgreSQL cleanly, writes a checksum into every page and starts both again. RADIUS does not answer for that while - seconds for a database this size.":
        "Čistě zastaví otp a PostgreSQL, zapíše kontrolní součet do každé stránky a oba znovu spustí. RADIUS po tu dobu neodpovídá - u databáze této velikosti jde o sekundy.",
    "Then on the other node": "Pak na druhém uzlu",
    "The same command there, once the first is back in service.": "Tentýž příkaz tam, až bude první uzel zpět v provozu.",
    "Nothing in otp changes: the same rows, the same replication. Without a battery-backed write cache, or on a disk array that may say written before it is, the checksums are what tell you a page went wrong.":
        "V otp se nic nemění: stejné řádky, stejná replikace. Bez zápisové cache s baterií, nebo na diskovém poli, které může hlásit zapsáno dřív, než to zapsané je, jsou to právě kontrolní součty, co prozradí poškozenou stránku.",
    "on every node": "zapnuto na všech uzlech",
    "on": "zapnuto",
    "off": "vypnuto",
    "this node has not begun yet - it waits for the other nodes to be in service":
        "tento uzel ještě nezačal - čeká, až budou ostatní uzly v provozu",
}
P370 = {
    "Nothing comes over from {0} to {1}": "Z {0} do {1} nic nepřichází",
    "PostgreSQL on {0} cannot read its own log at the place where {1} stands. It happens when the storage lost a write PostgreSQL had been told was safe - a host or a disk array switched off with its write cache not yet written. Trying again does not help: {2} has to be rebuilt from {3}.":
        "PostgreSQL na {0} nedokáže přečíst svůj vlastní log v místě, kde stojí {1}. Stane se to, když úložiště ztratí zápis, o kterém PostgreSQL dostal potvrzení, že je bezpečně uložený - hostitel nebo diskové pole vypnuté dřív, než se zapsala jeho zápisová cache. Opakování nepomůže: {2} je potřeba přestavět z {3}.",
    "cannot read its own log for {0}": "nedokáže přečíst svůj log pro {0}",
    "writes, and keeps what {0} has not taken": "zapisuje a drží, co {0} ještě nepřevzal",
    "misses what {0} wrote since": "chybí mu, co {0} od té doby zapsal",
    "takes what {0} writes": "přebírá, co {0} zapisuje",
    "not taken for {0} · {1} waiting": "nepřevzato {0} · čeká {1}",
    "not taken for {0}": "nepřevzato {0}",
    "the other way goes: {0} has everything {1} wrote": "opačný směr běží: {0} má vše, co {1} zapsal",
    "Rebuild {0} from {1}": "Přestavět {0} z {1}",
    "Rebuild {0} from {1}…": "Přestavět {0} z {1}…",
    "Rebuild this node from {0}…": "Přestavět tento uzel z {0}…",
    "{0} copies what it has first, empties its tables and takes every row from {1}; both directions are made afresh. It is out of service for the minute it takes - {2} answers RADIUS.":
        "{0} si nejdřív zkopíruje, co má, vyprázdní své tabulky a převezme všechny řádky z {1}; oba směry se založí znovu. Po tu minutu je mimo provoz - RADIUS obsluhuje {2}.",
    "Or as root on {0}:": "Nebo jako root na {0}:",
    "{0} does not take what {1} writes": "{0} nepřebírá, co {1} zapisuje",
    "What {0} writes does not come here": "Co {0} zapisuje, sem nepřichází",
    "{0} has not taken what this node writes for {1}": "{0} nepřevzal, co tento uzel zapisuje, už {1}",
    "what {0} writes does not come here (not running)": "co {0} zapisuje, sem nepřichází (neběží)",
    "what {0} writes does not come here (paused)": "co {0} zapisuje, sem nepřichází (pozastaveno)",
    "It is kept here for {0} and comes over by itself once it is taken again - a restart or a short cut is nothing. Longer than that, look at {1}: is otp and its PostgreSQL running there, and what does otp --ha-status say on it?":
        "Drží se tu pro {0} a přejde samo, jakmile ho zase začne přebírat - restart nebo krátký výpadek nevadí. Trvá-li to déle, podívejte se na {1}: běží tam otp a jeho PostgreSQL a co tam říká otp --ha-status?",
    "Asked of {0}": "Požádáno na {0}",
    "{0} is being rebuilt from {1}": "{0} se přestavuje z {1}",
    "{0} was rebuilt from {1}": "{0} je přestavěný z {1}",
    "The rebuild of {0} failed": "Přestavba {0} selhala",
    "{0} did not rebuild itself": "{0} se nepřestavěl",
    "asked - {0} takes it up within a few seconds": "požádáno - {0} začne během pár sekund",
    "{0} takes the rows of {1} as it should - not rebuilt on a word from there. If it is meant, rebuild it on its own pages.":
        "{0} přebírá řádky z {1}, jak má - na pokyn odtamtud se nepřestaví. Pokud to tak má být, přestavte ho na jeho vlastních stránkách.",
    "begun on {0}": "zahájeno na {0}",
    "{0} never began its part - nothing was changed on any node yet.": "{0} svou část nezačal - na žádném uzlu se zatím nic nezměnilo.",
    "{0} has not begun its part for {1}": "{0} svou část nezačal už {1}",
    "the upgrade has not reached {0}: the replication from {1} to {2} is broken - stop the upgrade, rebuild {3} (Settings → High availability), then start it again":
        "upgrade se na {0} nedostal: replikace z {1} do {2} je poškozená - zastavte upgrade, přestavte {3} (Nastavení → Vysoká dostupnost) a spusťte ho znovu",
    "the upgrade has not reached {0}: {1} does not take what {2} writes - see Settings → High availability":
        "upgrade se na {0} nedostal: {1} nepřebírá, co {2} zapisuje - viz Nastavení → Vysoká dostupnost",
    "{0} has not been heard from for {1} - it cannot begin": "{0} se neozval už {1} - nemůže začít",
    "{0} has not taken up its part yet": "{0} svou část ještě nezačal",
    "{0} damaged page(s) found": "nalezeno poškozených stránek: {0}",
    "on {0} of {1} nodes": "zapnuto na {0} z {1} uzlů",
    "{0} page(s) PostgreSQL found changed by the storage - see docs/the-database.md":
        "stránek, které PostgreSQL našel změněné úložištěm: {0} - viz docs/the-database.md",
    "what this node writes cannot be read for {0}: {1}": "co tento uzel zapisuje, nejde pro {0} přečíst: {1}",
    "what {0} writes does not come here: {1}": "co {0} zapisuje, sem nepřichází: {1}",
}
