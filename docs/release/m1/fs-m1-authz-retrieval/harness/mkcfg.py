import json, secrets
d1 = ("Velmora glacier lattice notes.\n\n"
 "The Velmora glacier lattice is an invented structure used only for this test. "
 "Its ice ribs grow in a hexagonal pattern and are counted every spring by the Tarnwick survey team.\n\n"
 "Each rib of the Velmora lattice stores meltwater in narrow channels. When the channels freeze again, "
 "the lattice becomes stiffer and the survey team records a higher rib count.\n\n"
 "The Tarnwick survey compares the Velmora glacier lattice with older drawings to see how the ribs have moved.\n")
d2 = ("Quandrel copper orchard notes.\n\n"
 "The Quandrel copper orchard is an invented garden used only for this test. "
 "Its copper trees are pruned each autumn by the Ellisford growers.\n\n"
 "The bark of a Quandrel copper tree turns green after rain, and the Ellisford growers polish the trunks by hand.\n\n"
 "Visitors to the Quandrel orchard follow a spiral path between the copper trees.\n")
cfg = {"email_a": f"u1-{secrets.token_hex(4)}@example.test", "email_b": f"u2-{secrets.token_hex(4)}@example.test",
       "pw": "m1ret-" + secrets.token_hex(8), "d1_name": "velmora-notes.txt", "d1_text": d1,
       "d2_name": "quandrel-notes.txt", "d2_text": d2, "phrase_a": "Velmora glacier lattice ribs",
       "phrase_b": "Quandrel copper orchard trees", "timeout": 600}
json.dump(cfg, open("/home/user/w/lane/cfg.json", "w"), indent=1)
