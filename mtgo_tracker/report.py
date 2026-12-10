"""What an export writes: the CSV rows (your saved decks' lists and the cards
shown among them), the summary, and the log backup."""

import os
import shutil

from .cards import CARD_TYPES
from .history import MatchHistory, WinLoss
from .recency import RecentDecks
from .results import CARDS, DECK_LISTS, DECKS, GAMES, MATCHES
from .text import plural


def percent_text(record):
    """A WinLoss as the CSV files give it: "55.7", or "" with nothing decided."""
    return f"{100.0 * record.rate:.1f}" if record.total else ""


class CsvRows:
    """Turns match records and deck statistics into rows of the CSV files."""

    @staticmethod
    def card_list(counter):
        """Cards most seen first: "Lightning Bolt; Mountain"."""
        return "; ".join(name for name, _ in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0])))

    @staticmethod
    def blank(value):
        return "" if value is None else value

    @staticmethod
    def archetype(archetype):
        return archetype.name if archetype else ""

    def match_row(self, record):
        match, hero, opp = record.match, record.hero, record.opponent
        return {
            "date": f"{match.when:%Y-%m-%d %H:%M}", "match_id": match.match_id,
            "opponent": opp, "result": record.result, "score": record.outcome.score,
            "games": "".join(g.result_for(hero) for g in match.games),
            "g1_play_draw": match.games[0].play_draw(hero) if match.games else "",
            "your_roll": match.rolls.get(hero, ""), "opp_roll": match.rolls.get(opp, ""),
            "format": record.format,
            "your_deck": record.your_deck,
            "your_list": record.saved_deck.name if record.saved_deck else "",
            "your_archetype": self.archetype(record.your_archetype),
            "opp_deck": record.opp_deck, "opp_archetype": record.their_archetype,
            "opp_archetype_found": self.archetype(record.opp_archetype),
            "opp_colors": record.opp_colors,
            "opp_cards": self.card_list(record.opp_cards),
            "your_cards": self.card_list(record.your_cards),
            "notes": "; ".join(record.notes()), "log_file": match.path,
            "venue": record.venue,
        }

    def game_rows(self, record):
        match, hero, opp = record.match, record.hero, record.opponent
        return [{
            "date": f"{match.when:%Y-%m-%d %H:%M}", "match_id": match.match_id,
            "opponent": opp, "game": g.number, "result": g.result_for(hero),
            "play_draw": g.play_draw(hero),
            "your_mulligans": self.blank(g.mulligans(hero)),
            "opp_mulligans": self.blank(g.mulligans(opp)),
            "turns": g.turns or "", "how_it_ended": g.how_it_ended(hero),
            "your_deck": record.your_deck,
            "your_archetype": self.archetype(record.your_archetype),
            "opp_deck": record.opp_deck, "opp_archetype": record.their_archetype,
            "opp_cards": self.card_list(g.cards.get(opp, {})),
            "your_cards": self.card_list(g.cards.get(hero, {})),
        } for g in match.games]

    @staticmethod
    def deck_row(stats):
        return {
            "deck": stats.name, "archetype": stats.archetype, "format": stats.format,
            "matches": stats.matches,
            "match_wins": stats.match_record.wins, "match_losses": stats.match_record.losses,
            "match_win_pct": percent_text(stats.match_record),
            "game_wins": stats.game_record.wins, "game_losses": stats.game_record.losses,
            "game_win_pct": percent_text(stats.game_record),
            "first_played": f"{stats.first_played:%Y-%m-%d}",
            "last_played": f"{stats.last_played:%Y-%m-%d}",
            "lists": "; ".join(stats.lists),
            "default_name": stats.default_name or stats.name,
        }

    def deck_list_rows(self, library):
        """deck_lists.csv: every card of every saved deck, by the deck it counts
        as, the latest saved first; its main deck, then its sideboard, each by
        type (in CARD_TYPES' order), mana value and name."""
        decks = sorted(library.decks, key=lambda d: d.saved, reverse=True)
        decks.sort(key=lambda d: self.deck_of(d).casefold())
        rows = []
        for deck in decks:
            base = {"deck": self.deck_of(deck), "list": deck.name,
                    "saved": f"{deck.saved:%Y-%m-%d %H:%M}", "format": deck.format,
                    "archetype": self.archetype(deck.archetype)}
            for section, cards in (("main", deck.decklist.main), ("sideboard", deck.decklist.side)):
                for card in sorted(cards, key=lambda name, deck=deck: self.card_order(deck, name)):
                    facts = deck.card_facts(card)
                    rows.append(dict(base, section=section, copies=cards[card], card=card,
                                     type=facts.kind, mana_value=self.blank(facts.mana_value),
                                     mana_cost=facts.cost, colors=facts.colors))
        return rows

    def card_rows(self, history, card_db):
        """cards.csv: every card you or an opponent showed in the history's
        matches, by name as the logs give it, with what MTGO's card database
        (card_db) says of it: its type (blank, with the rest, for a card the
        database doesn't know), mana value, cost and colors. None without
        the database."""
        if card_db is None:
            return []
        names = {name for record in history
                 for cards in (record.opp_cards, record.your_cards) for name in cards}
        rows = []
        for name in sorted(names, key=lambda name: (name.casefold(), name)):
            facts = card_db.facts_named(name)
            rows.append({"card": name, "type": facts.kind,
                         "mana_value": self.blank(facts.mana_value),
                         "mana_cost": facts.cost, "colors": facts.colors})
        return rows

    @staticmethod
    def deck_of(saved_deck):
        """The name of the deck a saved deck counts as."""
        return saved_deck.bundle.name if saved_deck.bundle else saved_deck.name

    @staticmethod
    def card_order(saved_deck, card):
        facts = saved_deck.card_facts(card)
        rank = CARD_TYPES.index(facts.kind) if facts.kind in CARD_TYPES else len(CARD_TYPES)
        return rank, 99 if facts.mana_value is None else facts.mana_value, card.casefold()


class Export:
    """Writes a history to a results folder."""

    def __init__(self, folder, rows=None):
        self.folder = folder
        self.rows = rows or CsvRows()

    def write(self, history, deck_stats, summary, library=None):
        """Write every file (deck_lists.csv has the lists of library's saved
        decks and cards.csv what its card database says of the cards shown,
        each only a header without them); returns (matches written, games
        written). Raises PermissionError when a file is open in another
        program."""
        match_rows = [self.rows.match_row(r) for r in history]
        game_rows = [row for r in history for row in self.rows.game_rows(r)]
        self.folder.create()
        self.folder.write(MATCHES, match_rows)
        self.folder.write(GAMES, game_rows)
        self.folder.write(DECKS, [self.rows.deck_row(s) for s in deck_stats])
        self.folder.write(DECK_LISTS, self.rows.deck_list_rows(library) if library else [])
        self.folder.write(CARDS, self.rows.card_rows(
            history, library.card_db if library is not None else None))
        self.folder.write_summary(summary)
        return len(match_rows), len(game_rows)


class SummaryReport:
    """summary.txt: your record overall, by situation, by deck and archetype,
    against the decks you met, and the opponents and cards you met most.

    The deck and archetype tables list only what recent (a RecentDecks) keeps,
    and say how many they leave out; those matches still count everywhere else.
    removed is how many matches you removed were left out of the history."""

    LABEL = 26  # the width of the label column
    MORE_ARCHETYPES = 20  # opponents' archetypes listed before the rest are summed up

    def __init__(self, history, deck_stats, decks_title, recent=None, removed=0):
        self.history = history
        self.deck_stats = deck_stats
        self.decks_title = decks_title
        self.recent = recent if recent is not None else RecentDecks()
        self.removed = removed
        self.out = []

    def text(self):
        self.out = []
        for section in (self.overall, self.decks, self.archetypes, self.opponent_decks,
                        self.opponent_archetypes, self.opponents, self.cards):
            section()
        return "\n".join(self.out)

    @staticmethod
    def pct(record):
        return f"{100.0 * record.rate:5.1f}%" if record.total else "   n/a"

    def row(self, label, record, extra=""):
        self.out.append(f"  {label:<{self.LABEL}} {record.wins:>4}-{record.losses:<4} "
                        f"{self.pct(record)}{extra}")

    def heading(self, text):
        self.out.append("")
        self.out.append(text)

    def overall(self):
        h = self.history
        self.out.append(f"MTGO match history for {h.hero}")
        self.out.append(f"{plural(len(h), 'match')} from {h.first:%Y-%m-%d} to {h.last:%Y-%m-%d}")
        changes = self.changes()
        if changes:
            self.out.append(f"({changes})")
        self.out.append("")
        unclear = h.unclear()
        self.row("Matches", h.match_record(),
                 f"   (+{unclear} with no clear result)" if unclear else "")
        for label, record in h.game_splits():
            self.row(label, record)
        recent = h.recent(20)
        self.row(f"Last {len(recent)} matches", h.match_record(recent))

    def changes(self):
        """What you changed about the matches counted, in words, or ""."""
        added = self.history.matches_added()
        parts = []
        if added:
            parts.append(f"including {plural(added, 'match')} you added yourself")
        if self.removed:
            parts.append(f"not counting {plural(self.removed, 'match')} you removed")
        return ", and ".join(parts)

    def deck_table(self, title, stats, show_lists):
        width = max([self.LABEL] + [len(s.name) for s in stats])
        self.heading(title)
        if stats:
            self.out.append(f"  {'':<{width}} {'matches':^16}   {'games':^16}".rstrip())
        for s in stats:
            m, g = s.match_record, s.game_record
            self.out.append(f"  {s.name:<{width}} {m.wins:>4}-{m.losses:<4} {self.pct(m)}"
                            f"   {g.wins:>4}-{g.losses:<4} {self.pct(g)}")
            others = s.lists[1:] if show_lists else []
            if len(others) > 4:
                others = others[:3] + [f"{len(others) - 3} more (see decks.csv)"]
            if others:
                self.out.append(f"      includes {', '.join(others)}")

    def left_out(self, count, kind, more=""):
        """The line under a table saying how many rows it left out as not played lately."""
        if count:
            verb = "is" if count == 1 else "are"
            self.out.append(f"  ({plural(count, kind)} not {self.recent.label} {verb} "
                            f"left out{more})")

    def decks(self):
        if self.history.has_deck_names():
            listed, old = self.recent.split(self.deck_stats)
            self.deck_table(self.decks_title, listed, show_lists=True)
            self.left_out(sum(s.known for s in old), "archetype", "; decks.csv lists every one")

    def archetypes(self):
        stats = self.history.archetype_stats()
        if stats:
            listed, old = self.recent.split(stats)
            self.deck_table("Your archetypes as MTGOFormatData names them:", listed,
                            show_lists=False)
            self.left_out(len(old), "archetype")

    def opponent_decks(self):
        if self.history.signatures:
            self.heading("Against opponent decks (match record):")
            for name, record in self.history.opponent_decks():
                self.row(name, record)

    def opponent_archetypes(self):
        h = self.history
        set_yourself = h.archetypes_set()
        if not h.archetypes and not set_yourself:
            return
        tally = h.opponent_archetypes()
        known = [(n, r) for n, r in tally if n != MatchHistory.UNKNOWN_ARCHETYPE]
        if not known:
            return
        self.heading("Against opponents' archetypes (match record):")
        for name, record in known[:self.MORE_ARCHETYPES]:
            self.row(name, record)
        rest = known[self.MORE_ARCHETYPES:]
        if rest:
            self.row(f"{len(rest)} more archetypes", sum((r for _, r in rest), WinLoss()))
        for name, record in tally[len(known):]:
            self.row(name, record)
        if not h.archetypes:
            self.out.append("  (archetypes you set yourself)")
        elif set_yourself:
            self.out.append("  (archetypes as github.com/Badaro/MTGOFormatData defines them, except in "
                            f"{plural(set_yourself, 'match')} where you set it yourself)")
        else:
            self.out.append("  (archetypes as github.com/Badaro/MTGOFormatData defines them)")

    def opponents(self):
        repeat = self.history.frequent_opponents(5)
        if repeat:
            self.heading("Opponents you've played most:")
            for name, record, n in repeat:
                self.out.append(f"  {name:<{self.LABEL}} {n:>3} matches, "
                                f"{record.wins}-{record.losses}")

    def cards(self):
        faced = self.history.faced_cards(15)
        if faced:
            self.heading("Cards you faced in the most matches:")
            for card, n in faced:
                self.out.append(f"  {card:<40} {n:>4}")


class LogBackup:
    """Copies MTGO's logs into a folder (a clean reinstall of MTGO deletes them),
    keeping each match's date."""

    def __init__(self, folder):
        self.folder = folder

    def save(self, logs):
        """Copy the logs that are new or have grown; returns how many."""
        os.makedirs(self.folder, exist_ok=True)
        copied = 0
        for log in logs:
            target = os.path.join(self.folder, log.name)
            if not os.path.exists(target) or os.path.getsize(target) < log.size:
                shutil.copy2(log.path, target)
                os.utime(target, (log.modified, log.modified))  # keep the match date
                copied += 1
        return copied
