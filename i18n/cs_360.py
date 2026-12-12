# 1.0.360: Settings -> High availability -> Snapshots and disk backups (a node put back to a snapshot).
S360 = {
    'Snapshots and disk backups': 'Snapshoty a zálohy disku',
    'A node put back to a snapshot of its virtual machine (VMware, Hyper-V, Veeam) or to a disk backup comes back behind what the other node already took from it, and the two databases drift apart without an error anywhere. Each heartbeat carries a link of a chain the other node checks, so both nodes know within a minute.':
        'Uzel vrácený do snapshotu virtuálního stroje (VMware, Hyper-V, Veeam) nebo do zálohy disku se vrátí pozadu za tím, co od něj druhý uzel už převzal, a obě databáze se rozejdou, aniž by kdekoli nastala chyba. Každý heartbeat nese článek řetězu, který druhý uzel kontroluje, takže to oba uzly poznají do minuty.',
    'Still here': 'Ještě tady',
    'Gone from this node': 'Z tohoto uzlu zmizelo',
    'this node went back': 'tento uzel se vrátil',
    'neither node went back': 'žádný uzel se nevrátil',
    'checking…': 'ověřuji…',
    'Put back to an older copy of its disk': 'Vrácen do starší kopie disku',
    'This node went back in time': 'Tento uzel se vrátil v čase',
    'Here now': 'Teď tady',
    'Already taken by the other node': 'Už převzal druhý uzel',
    'found': 'zjištěno',
    'Then check': 'Pak zkontrolujte',
    'This card turns green, and otp --ha-compare says the same on both nodes.':
        'Tato karta zezelená a otp --ha-compare ukáže na obou uzlech totéž.',
    'It was not put back…': 'Nebyl vrácen…',
    'The other node': 'Druhý uzel',
    'stepped aside - this node answers RADIUS': 'ustoupil stranou – RADIUS obsluhuje tento uzel',
    'Set aside…': 'Pominout…',
    'Set it aside': 'Pominout',
    'Only when the other node was rebuilt by other means, or you are sure it was not put back. This node takes its chain as it is from now on.':
        'Jen když byl druhý uzel přestavěn jinak, nebo jste si jisti, že vrácen nebyl. Tento uzel od teď bere jeho řetěz tak, jak je.',
    'It was not put back?': 'Nebyl vrácen?',
    'Only when you are sure that this node was not put back to an older copy of its disk. If it was, its database stays apart from the other node’s for good - rebuild it instead.':
        'Jen když jste si jisti, že tento uzel nebyl vrácen do starší kopie disku. Pokud byl, jeho databáze zůstane od databáze druhého uzlu natrvalo odlišná – raději ho přestavte.',
    'It was not': 'Nebyl',
    'Set it aside for good': 'Pominout natrvalo',
    'Both nodes start new chains and check each other again from now on. What was found is written down as an event.':
        'Oba uzly začnou nové řetězy a od teď se znovu kontrolují. Co se zjistilo, se zapíše jako událost.',
    'heartbeat': 'heartbeat',
    'this page': 'tato stránka',
    'went back - see above': 'vrátil se – viz výše',
    'no other node yet': 'zatím žádný další uzel',
    'apart': 'rozpojeno',
    'checked both ways': 'ověřeno oběma směry',
    'its chain checked here': 'jeho řetěz se ověřuje tady',
    'a version before 1.0.360: no chain yet': 'verze před 1.0.360: zatím bez řetězu',
    'waiting for its next heartbeat': 'čeká na jeho další heartbeat',
    'When a node finds it went back': 'Když uzel zjistí, že se vrátil',
    'Warn': 'Varovat',
    'as until now': 'jako dosud',
    'An event, the problem on top of every page, a mail of the alerts and healthz?check=all degraded. RADIUS goes on answering on both nodes.':
        'Událost, problém nahoře na každé stránce, mail z alertů a healthz?check=all „degraded“. RADIUS dál odpovídá na obou uzlech.',
    'Step aside until rebuilt': 'Ustoupit stranou do přestavby',
    'All of that, and the node that went back is out of service: RADIUS not answered there, the VIP address to the other node - only while the other node answers. Over by itself once rebuilt.':
        'Totéž a navíc uzel, který se vrátil, je mimo provoz: RADIUS tam neodpovídá a VIP adresa přejde na druhý uzel – jen dokud druhý uzel odpovídá. Po přestavbě to skončí samo.',
    'Step aside then': 'Tedy ustoupit',
    'A node that went back stops answering RADIUS until it is rebuilt - only while the other node answers, so never both. Both nodes follow it within seconds.':
        'Uzel, který se vrátil, přestane odpovídat na RADIUS, dokud nebude přestavěn – jen dokud odpovídá druhý uzel, takže nikdy oba. Oba uzly to převezmou během několika sekund.',
    'set aside - both nodes check each other again from now on': 'pominuto – oba uzly se od teď znovu kontrolují',
    'set aside': 'pominuto',
    'kept - each node follows it within seconds': 'uloženo – každý uzel se tím během několika sekund řídí',
    'A node put back to a snapshot': 'Uzel vrácený do snapshotu',
}
P360 = {
    '{0} went back': '{0} se vrátil',
    '{0} had already taken heartbeat {1} from this node; this node remembers only {2}. At least {3} of what was written here is not on it, and what {4} wrote since partly never comes over - the two databases drift apart.':
        '{0} už od tohoto uzlu převzal heartbeat {1}; tento uzel si pamatuje jen {2}. Nejméně {3} z toho, co se tu zapsalo, na něm chybí, a co {4} mezitím zapsal, sem zčásti nikdy nedorazí – obě databáze se rozcházejí.',
    'heartbeat {0}': 'heartbeat {0}',
    '≥ {0} missing': 'chybí ≥ {0}',
    'up to heartbeat {0}': 'do heartbeatu {0}',
    'heartbeats {0}–{1}': 'heartbeaty {0}–{1}',
    'at least {0}': 'nejméně {0}',
    'said by {0}': 'hlásí {0}',
    'proved by the chain {0} holds': 'doloženo řetězem, který drží {0}',
    'stepped aside: {0} answers RADIUS': 'ustoupil stranou: RADIUS obsluhuje {0}',
    'Rebuild this node from {0}': 'Přestavět tento uzel z {0}',
    'Rebuild this node from {0}…': 'Přestavět tento uzel z {0}…',
    'Its tables emptied and every row copied over from {0}, both directions made afresh. A copy of what is here is made first.':
        'Jeho tabulky se vyprázdní, všechny řádky se zkopírují z {0} a oba směry se nastaví znovu. Nejdřív se udělá kopie toho, co je tady.',
    '{0} went back to an older copy of its disk': '{0} se vrátil do starší kopie disku',
    'Its heartbeat came back as {0} after {1} had been seen here: what it wrote since partly does not reach this node, and what this node wrote meanwhile is not on it.':
        'Jeho heartbeat se vrátil na {0}, ačkoli tady už byl vidět {1}: co od té doby zapsal, sem zčásti nedorazí, a co mezitím zapsal tento uzel, na něm není.',
    '{0} found it by itself: at least {1} of what was written on it is missing.':
        '{0} to zjistil sám: chybí na něm nejméně {1} zápisů.',
    'Rebuild it from this node - on {0}: Settings → High availability → Rebuild this node from the other.':
        'Přestavte ho z tohoto uzlu – na {0}: Nastavení → Vysoká dostupnost → Přestavět tento uzel z druhého.',
    'Set aside what was found about {0}': 'Pominout, co se zjistilo o {0}',
    'not checked: {0} runs a version before 1.0.360': 'neověřeno: {0} běží na verzi před 1.0.360',
    'its chain checked by {0}': 'jeho řetěz ověřuje {0}',
    'this node was put back to an older copy of its disk (a snapshot or a disk backup): at least {0} of what was written here is missing and the nodes drift apart - rebuild it from {1}: Settings → High availability{2}':
        'tento uzel byl vrácen do starší kopie disku (snapshot nebo záloha disku): nejméně {0} zápisů tu chybí a uzly se rozcházejí – přestavte ho z {1}: Nastavení → Vysoká dostupnost{2}',
    '{0} went back to an older copy of its disk (a snapshot or a disk backup) - rebuild it from this node: on {1}, Settings → High availability':
        '{0} se vrátil do starší kopie disku (snapshot nebo záloha disku) – přestavte ho z tohoto uzlu: na {1}, Nastavení → Vysoká dostupnost',
}
