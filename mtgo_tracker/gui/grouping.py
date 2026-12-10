"""Your decks put in the archetypes you chose since the last update, so the
window shows them at once, as the next update will (see edits.ArchetypeDecks).

An update wrote which archetype each of your saved decks counts toward
(deck_lists.csv). ArchetypeRegrouping takes the decks you chose archetypes for
out of theirs and puts them together; a deck you didn't goes on counting
toward the archetype it did, or, when the decks it counted with all went to
one archetype of yours, toward that one. An archetype that changes is named
the way an update names one, from its decks; the others keep their names.
"""

import collections
import datetime as dt

from ..decks import SavedDeck

LIST_SEPARATOR = "; "


class ArchetypeRegrouping:
    """The rows an update wrote, regrouped by groups (saved deck name -> the
    key of the archetype you chose for it). renamed maps an archetype's name
    in the rows to the one it has after; changed says whether any did."""

    def __init__(self, deck_rows, list_rows, match_rows, groups):
        self.deck_rows, self.list_rows, self.match_rows = deck_rows, list_rows, match_rows
        self.groups = dict(groups)
        self.archetype_of = {}  # a saved deck's name -> the archetype it counts toward after
        self.changed = False
        if self.groups and list_rows:
            self.regroup()

    def regroup(self):
        lists = collections.OrderedDict()  # a saved deck's name -> what deck_lists.csv says of it
        members = collections.OrderedDict()  # an archetype's name in the rows -> its decks' names
        for row in self.list_rows:
            if row["list"] and row["list"] not in lists:
                lists[row["list"]] = row
                members.setdefault(row["deck"], []).append(row["list"])
        before = {name: row["deck"] for name, row in lists.items()}

        def key(name):
            if name in self.groups:
                return "chosen", self.groups[name]
            chosen = {self.groups[other] for other in members[before[name]] if other in self.groups}
            return ("chosen", chosen.pop()) if len(chosen) == 1 else ("as before", before[name])

        after = collections.OrderedDict()
        for name in lists:
            after.setdefault(key(name), []).append(name)
        new = [names for names in after.values() if set(names) != set(members[before[names[0]]])]
        if not new:
            return
        self.changed = True
        defaults = {row["deck"]: row.get("default_name") or row["deck"] for row in self.deck_rows}
        kept = {before[names[0]] for names in after.values() if names not in new}
        taken = {defaults.get(name, name).casefold() for name in kept}
        taken |= {name.casefold() for name in kept}
        taken |= {row["deck"].casefold() for row in self.deck_rows if not row["lists"]}
        played = collections.Counter(row["your_list"] for row in self.match_rows if row["your_list"])

        def order(name):
            row = lists[name]
            saved = self.parse_saved(row["saved"]) or dt.datetime.min
            return not SavedDeck.AUTO_NAME_RE.match(name), played[name], saved

        named = []
        for names in new:
            names.sort(key=order, reverse=True)
            named.append(names)
        named.sort(key=lambda names: (-sum(played[n] for n in names), names[0]))
        rows = []
        for names in named:
            first = lists[names[0]]
            wanted = (first["archetype"] if SavedDeck.AUTO_NAME_RE.match(names[0])
                      and first["archetype"] else names[0])
            name, n = wanted, 1
            while name.casefold() in taken:
                n += 1
                name = f"{wanted} ({n})"
            taken.add(name.casefold())
            for member in names:
                self.archetype_of[member] = name
            if any(played[member] for member in names):
                rows.append({"deck": name, "archetype": first["archetype"],
                             "format": first["format"], "lists": LIST_SEPARATOR.join(names),
                             "default_name": name})
        gone = {before[name] for name in self.archetype_of}
        self.deck_rows[:] = [row for row in self.deck_rows if row["deck"] not in gone] + rows
        for row in self.list_rows:
            row["deck"] = self.archetype_of.get(row["list"], row["deck"])
        for row in self.match_rows:
            row["your_deck"] = self.archetype_of.get(row["your_list"], row["your_deck"])

    @staticmethod
    def parse_saved(text):
        try:
            return dt.datetime.strptime(text, "%Y-%m-%d %H:%M")
        except (TypeError, ValueError):
            return None
