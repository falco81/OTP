# 1.0.371: the data checksums switched on from the pages, one node at a time.
S371 = {
    "Out of service": "Mimo provoz",
    "PostgreSQL stopped": "PostgreSQL zastaven",
    "Checksums written": "Součty zapsány",
    "PostgreSQL started": "PostgreSQL spuštěn",
    "Replication back": "Replikace běží",
    "Back in service": "Zpět v provozu",
    "Switch on": "Zapnout",
    "Switch on here": "Zapnout zde",
    "Switch them on": "Zapnout je",
    "Switching on": "Zapíná se",
    "being switched on": "zapínají se",
    "in maintenance": "v údržbě",
    "What it says": "Co vypisuje",
    "Or as root on the node": "Nebo jako root na uzlu",
    "first - the page stays up meanwhile": "nejdřív - stránka mezitím běží dál",
    "then the other node": "pak druhý uzel",
    "A checksum is being written into every page": "Do každé stránky se zapisuje kontrolní součet",
    "Waiting for the replication to go both ways again": "Čeká se, až replikace znovu poběží oběma směry",
    "otp on this node is restarting its database - the page carries on by itself in a few seconds":
        "otp na tomto uzlu restartuje svou databázi - stránka za pár sekund pokračuje sama",
    "A single server: RADIUS and these pages do not answer meanwhile - seconds for a database this size.":
        "Samostatný server: RADIUS ani tyto stránky mezitím neodpovídají - u databáze této velikosti sekundy.",
    "It is the node of this page: the page goes quiet for those seconds and carries on by itself.":
        "Je to uzel této stránky: stránka na těch pár sekund ztichne a pak pokračuje sama.",
    "it ended without saying why": "skončilo bez udání důvodu",
    "Then on the other node": "Pak na druhém uzlu",
    "The same command there, once the first is back in service.": "Stejný příkaz tam, jakmile je první uzel zpět v provozu.",
    "As root on one node": "Jako root na jednom uzlu",
    "As root on this server": "Jako root na tomto serveru",
    "they are on already": "už jsou zapnuté",
    "no other node is in service to answer RADIUS meanwhile": "žádný jiný uzel není v provozu, aby mezitím odpovídal na RADIUS",
    "the replication between the nodes is broken - rebuild first": "replikace mezi uzly je poškozená - nejdřív přestavte uzel",
    "the replication between the nodes does not go both ways now": "replikace mezi uzly teď neběží oběma směry",
    "the root helper of this node is not set up (otp-web.path)": "pomocník s právy roota není na tomto uzlu nastavený (otp-web.path)",
}
P371 = {
    "Switch the data checksums of {0} on": "Zapnout kontrolní součty dat na {0}",
    "Switching on the data checksums of {0}": "Zapínají se kontrolní součty dat na {0}",
    "The data checksums of {0} are on": "Kontrolní součty dat na {0} jsou zapnuté",
    "The data checksums of {0} were not switched on": "Kontrolní součty dat na {0} se nezapnuly",
    "Asked of {0}": "Požádáno o {0}",
    "asked by {0} (pages, on {1})": "spustil {0} (stránky, na {1})",
    "asked by {0}": "spustil {0}",
    "{0} takes it up within a few seconds": "{0} se do toho pustí během pár sekund",
    "asked - {0} takes it up within a few seconds": "zadáno - {0} se do toho pustí během pár sekund",
    "{0} goes out of service - the other node answers RADIUS": "{0} jde mimo provoz - na RADIUS odpovídá druhý uzel",
    "{0} goes out of service": "{0} jde mimo provoz",
    "PostgreSQL of {0} is stopped cleanly, every write on disk first": "PostgreSQL na {0} se čistě zastavuje, nejdřív se vše zapíše na disk",
    "A checksum is being written into every page ({0})": "Do každé stránky se zapisuje kontrolní součet ({0})",
    "PostgreSQL of {0} is started again": "PostgreSQL na {0} se znovu spouští",
    "{0} comes back into service": "{0} se vrací do provozu",
    "Each page PostgreSQL reads on {0} is checked against its checksum from now on.":
        "Každá stránka, kterou PostgreSQL na {0} přečte, se od teď ověřuje podle svého kontrolního součtu.",
    "{0} stays in maintenance until it is put right - then Settings → Maintenance, or on it: otp --maintenance off. The database is as it was.":
        "{0} zůstává v údržbě, dokud se problém neodstraní - pak Nastavení → Údržba, nebo na něm: otp --maintenance off. Databáze je beze změny.",
    "{0} is put out of service, otp and PostgreSQL there are stopped cleanly, a checksum is written into every page of its database ({1}), and both are started again. Nothing in the database changes.":
        "{0} se dá mimo provoz, otp a PostgreSQL se na něm čistě zastaví, do každé stránky jeho databáze ({1}) se zapíše kontrolní součet a obojí se znovu spustí. V databázi se nic nezmění.",
    "{0} is put out of service, otp and PostgreSQL there are stopped cleanly, a checksum is written into every page of its database, and both are started again. Nothing in the database changes.":
        "{0} se dá mimo provoz, otp a PostgreSQL se na něm čistě zastaví, do každé stránky jeho databáze se zapíše kontrolní součet a obojí se znovu spustí. V databázi se nic nezmění.",
    "{0} answers RADIUS meanwhile; {1} is back in service once the replication goes both ways again - well under a minute for a database this size.":
        "Na RADIUS mezitím odpovídá {0}; {1} se vrátí do provozu, jakmile replikace znovu poběží oběma směry - u databáze této velikosti za necelou minutu.",
    "the checksums of {0} are being switched on - one node at a time": "na {0} se právě zapínají kontrolní součty - vždy jen jeden uzel",
    "the data checksums of {0} are being switched on": "na {0} se zapínají kontrolní součty dat",
    "{0} is not heard from": "{0} se neozývá",
    "{0} - wait for it to end": "{0} - počkejte, až skončí",
    "there is no node called {0}": "uzel {0} neexistuje",
    "{0} has not said yet whether they are on - it does within a few minutes of 1.0.371 there":
        "{0} zatím nenahlásil, jestli je má zapnuté - udělá to do pár minut, jakmile na něm poběží 1.0.371",
    "PostgreSQL of {0} is on its database server - switch them on there": "PostgreSQL uzlu {0} běží na databázovém serveru - zapněte je tam",
}
