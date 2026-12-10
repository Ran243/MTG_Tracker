"""A match log read into a Match of Games: who played, who won each game, how
it started and ended, and which cards each player showed."""

import collections
import re

from .logs import CARD_RE, TURN_RE


class UnusableLog(Exception):
    """A log that holds no match to count. Its message says why."""


class Game:
    """One game of a match, as the log tells it."""

    def __init__(self, number, chooser, on_play):
        self.number = number
        self.chooser = chooser  # who picked play/draw
        self.on_play = on_play
        self.hand = {}  # player -> opening hand size
        self.turns = 0
        self.winner = None
        self.end_actor = None  # player named in the line that ended it
        self.end_reason = ""  # won / conceded / lost / decked / timed out
        self.inferred_from = ""  # set when no result was logged and it was worked out
        self.post_concession = None  # a concession logged after the result
        self.cards = collections.defaultdict(collections.Counter)  # player -> card -> times
        self.textures = collections.defaultdict(dict)  # player -> {texture id: card name}
        self.only_seen = collections.defaultdict(set)  # player -> cards counted only as seen
        self.active = None  # whose turn it is, as far as the log has got
        self.last = None  # (player, text) of the last game action

    def add_card(self, player, card):
        """Count a card (a CARD_RE match) the player played, cast, cycled or
        discarded, or began the game with (see MatchLogParser.pregame_card)."""
        name = card.group(1).strip()
        self.cards[player][name] += 1
        self.only_seen[player].discard(name)
        if card.group(2):
            self.textures[player][int(card.group(2))] = name

    def saw_card(self, player, card):
        """Count a card (a CARD_RE match) the player showed in play, though
        no entry has them play or cast it (one Green Sun's Zenith found, say):
        it triggered, used an ability (from the hand or graveyard too, like
        channel), attacked, was attacked or blocked (see
        MatchLogParser.cards_shown). It counts once a game, and not at all if
        it counts already; a token isn't a card."""
        name = card.group(1).strip()
        if name.endswith(" Token") or name in self.cards[player]:
            return
        self.cards[player][name] = 1
        self.only_seen[player].add(name)
        if card.group(2):
            self.textures[player].setdefault(int(card.group(2)), name)

    def name_seen(self, whole_name):
        """Call the cards counted only as seen in play what deck lists call
        them. whole_name gives that name for a card's: a back face's is its
        front face's (Ajani, Nacatl Avenger is Ajani, Nacatl Pariah), and None
        says a name isn't a card's, which then doesn't count."""
        for player, names in self.only_seen.items():
            counted, textures = self.cards[player], self.textures[player]
            for name in sorted(names):
                whole = whole_name(name)
                if whole == name:
                    continue
                names.discard(name)
                del counted[name]
                if whole is None:
                    for texture in [t for t, seen in textures.items() if seen == name]:
                        del textures[texture]
                elif whole not in counted:
                    counted[whole] = 1
                    names.add(whole)

    def set_result(self, winner, actor, reason, inferred_from=""):
        self.winner = winner
        self.end_actor, self.end_reason = actor, reason
        self.inferred_from = inferred_from

    # The game from one player's side

    def result_for(self, player):
        """ "W", "L", or "?" when the log doesn't say."""
        if self.winner is None:
            return "?"
        return "W" if self.winner == player else "L"

    def play_draw(self, player):
        """ "play", "draw", or "" when the log doesn't say."""
        if self.on_play is None:
            return ""
        return "play" if self.on_play == player else "draw"

    def mulligans(self, player):
        """How many times the player mulliganed, or None when the log doesn't say."""
        size = self.hand.get(player)
        return None if size is None else max(0, 7 - size)

    def kept_seven(self, player):
        return self.hand.get(player, 0) >= 7

    def mulliganed(self, player):
        return self.hand.get(player, 7) < 7

    def how_it_ended(self, player):
        """Like "you conceded" or "opponent won (inferred: ...)", or ""."""
        if self.end_actor is None:
            return ""
        text = ("you " if self.end_actor == player else "opponent ") + self.end_reason
        if self.inferred_from:
            text += f" (inferred: {self.inferred_from})"
        return text


class Outcome:
    """A match's result from one player's side: games won and lost, "W", "L" or
    "?", and a note on how a tied score was settled (or why it wasn't)."""

    def __init__(self, won, lost, result, note=""):
        self.won, self.lost, self.result, self.note = won, lost, result, note

    @property
    def score(self):
        return f"{self.won}-{self.lost}"


class Match:
    """Two players' games, read from one log, or told by you: then added is
    the AddedMatch (see edits) it came from, and there's no log."""

    def __init__(self, match_id, when, path="", log=None):
        self.log = log
        self.match_id = match_id
        self.path = path
        self.when = when
        self.players = []
        self.rolls = {}
        self.games = []
        self.conceded_match = None  # who conceded the whole match, if anyone
        self.timed_out = None  # who ran out of time, if anyone
        self.added = None  # the AddedMatch, for a match you added yourself

    @classmethod
    def of_log(cls, log):
        """An empty match for a log to fill in."""
        return cls(log.match_id, log.played_at, log.path, log)

    def other(self, name):
        return self.players[1] if name == self.players[0] else self.players[0]

    def cards(self, name):
        """Every card the player showed in the match, with how many times."""
        total = collections.Counter()
        for g in self.games:
            total.update(g.cards.get(name, {}))
        return total

    def textures(self, name):
        """The texture id of each printing the player showed: {id: card name}."""
        seen = {}
        for g in self.games:
            seen.update(g.textures.get(name, {}))
        return seen

    def name_seen_cards(self, whole_name):
        """Call the cards seen in play what deck lists call them, in every
        game (see Game.name_seen)."""
        for g in self.games:
            g.name_seen(whole_name)

    def games_won(self, player):
        return sum(g.winner == player for g in self.games)

    def outcome(self, player):
        """The result from this player's side."""
        opp = self.other(player)
        won, lost = self.games_won(player), self.games_won(opp)
        if won != lost:
            return Outcome(won, lost, "W" if won > lost else "L")

        def who(p):
            return "you" if p == player else "opponent"

        if self.timed_out:  # MTGO gives the match to whoever didn't time out
            return Outcome(won, lost, "L" if self.timed_out == player else "W",
                           f"{who(self.timed_out)} timed out")
        if self.conceded_match:
            return Outcome(won, lost, "L" if self.conceded_match == player else "W",
                           f"{who(self.conceded_match)} conceded the match")
        if any(g.winner is None for g in self.games):
            return Outcome(won, lost, "?")  # the per-game note says which game is unresolved
        if self.games:
            return Outcome(won, lost, "?", f"tied {won}-{lost} with no further game in the log")
        return Outcome(won, lost, "?", "no game results in the log")


class MatchLogParser:
    """Reads a LogFile into a Match, or raises UnusableLog."""

    CHOICE_RE = re.compile(r" chooses to (not )?play first")
    ROLL_RE = re.compile(r" rolled a (\d+)")
    HAND_RE = re.compile(r" (?:begins the game with|mulligans to) (\w+) cards?")
    PLAY_RE = re.compile(r" (?:plays|casts|cycles) ")
    # before a game's first turn, what a card an opening hand held did: what
    # follows the card's name in the entry
    PREGAME_RE = re.compile(r" (puts|reveals) ")
    PREGAME_ENDS = {"puts": " onto the battlefield", "reveals": " from their opening hand"}
    NUMBER_WORDS = {w: i for i, w in enumerate(
        "zero one two three four five six seven eight nine ten".split())}
    NOT_GAME_ACTIONS = (" joined the game", " has left the game", " has lost connection")
    # the entries that show a card in play, though it may never have been cast: the
    # source of a triggered or an activated ability, the cards attacking (" is being
    # attacked by" them) and the planeswalker or battle they attack, and (in an entry
    # of its own, "@[Forest@:...@] blocks @[...@].") a card blocking. One entry can
    # hold several lines of these: an attack on a player and their planeswalker, say
    SOURCE_RE = re.compile(r" (?:puts a triggered ability from|activates an ability of) ")
    ATTACKED = " is being attacked by "
    BLOCKS = " blocks "
    LIST_GAP_RE = re.compile(r",? and |, ")  # between the cards of a list

    def parse(self, log):
        entries = log.entries()
        if any("Multiplayer Commander" in e or "@iMultiplayer" in e for e in entries):
            raise UnusableLog("multiplayer game")
        match = Match.of_log(log)
        match.players = self.players(entries)
        pre_game_concession = self.read_games(match, entries)
        self.infer_missing_results(match)
        match.conceded_match = (match.games[-1].post_concession if match.games
                                else pre_game_concession)
        if not match.games and match.conceded_match is None:
            raise UnusableLog("no games in log")
        return match

    def players(self, entries):
        """The two players, longest name first (so one name that starts another
        can't steal its lines)."""
        names = []
        for e in entries:
            if " joined the game" in e:
                name = e.split(" joined the game")[0].strip()
                if name and len(name) <= 40 and name not in names:
                    names.append(name)
        names.sort(key=len, reverse=True)
        if len(names) > 2:  # keep only the two who actually played
            active = {self.actor_of(e, names) for e in entries
                      if self.CHOICE_RE.search(e) or self.HAND_RE.search(e)
                      or self.ROLL_RE.search(e)}
            active.discard(None)
            names = sorted(active, key=len, reverse=True)
        if len(names) != 2:
            raise UnusableLog("couldn't identify exactly two players")
        return names

    def read_games(self, match, entries):
        """Go through the entries game by game. Returns who conceded before
        the first game began, if anyone."""
        names = match.players
        game = None
        pre_game_concession = None
        for e in entries:
            turn = TURN_RE.search(e)
            if turn and game is not None:
                game.turns = max(game.turns, int(turn.group(1)))
                if turn.start() == 0:  # "Turn 3: Alice", their name then stray bytes
                    tail = e[turn.end():].lstrip()
                    game.active = next((n for n in names if tail.startswith(n)), None)

            actor = self.actor_of(e, names)
            if actor is None:
                if game is not None and game.active is not None:  # blocking: whose turn it isn't
                    for blocker in self.blockers(e):
                        game.saw_card(match.other(game.active), blocker)
                continue
            rest = e[len(actor):]

            choice = self.CHOICE_RE.match(rest)
            if choice:  # each game starts with someone choosing play or draw
                on_play = match.other(actor) if choice.group(1) else actor
                game = Game(len(match.games) + 1, actor, on_play)
                match.games.append(game)
                continue

            roll = self.ROLL_RE.match(rest)
            if roll and not match.games:
                match.rolls[actor] = int(roll.group(1))
                continue

            if game is None:
                if rest.startswith(" has conceded"):
                    pre_game_concession = actor
                continue

            hand = self.HAND_RE.match(rest)
            if hand:
                size = self.to_int(hand.group(1))
                if size is not None:
                    game.hand[actor] = size
                continue

            if game.winner is None:
                reason = self.end_reason(rest)
                if reason:
                    game.set_result(actor if reason == "won" else match.other(actor),
                                    actor, reason)
                    if "timed out" in reason:
                        match.timed_out = actor
                    continue
            elif rest.startswith(" has conceded"):
                game.post_concession = actor
                continue

            play = self.PLAY_RE.match(rest)
            if play:
                card = CARD_RE.match(rest, play.end())
                if card:
                    game.add_card(actor, card)
            elif rest.startswith(" discards "):
                for card in CARD_RE.finditer(rest):
                    game.add_card(actor, card)
            else:
                begun = self.pregame_card(rest) if game.turns == 0 else None
                if begun:  # before the first turn: counts as played too
                    game.add_card(actor, begun)
                for player, card in self.cards_shown(match, game, actor, rest):
                    game.saw_card(player, card)

            if not rest.startswith(self.NOT_GAME_ACTIONS):
                game.last = (actor, rest)
        return pre_game_concession

    @classmethod
    def pregame_card(cls, rest):
        """The card an entry before a game's first turn has a player begin it
        with (rest is the entry after their name): one put onto the
        battlefield from their opening hand (a Leyline, Gemstone Caverns) or
        revealed from it (a Chancellor, Devourer of Destiny). None for any
        other entry."""
        action = cls.PREGAME_RE.match(rest)
        if not action:
            return None
        card = CARD_RE.match(rest, action.end())
        if card and rest.startswith(cls.PREGAME_ENDS[action.group(1)], card.end()):
            return card
        return None

    def cards_shown(self, match, game, actor, rest):
        """(player, card) for each card an entry shows in play (rest is the
        entry after the actor's name): the source of a triggered or an
        activated ability (the actor's), and in each line of an attack, the
        cards attacking (those of the player whose turn it is) and the
        planeswalker or battle they attack (its player's: "Alice's @[...@] is
        being attacked by"). [] for an entry that shows none."""
        source = self.SOURCE_RE.match(rest)
        if source:
            card = CARD_RE.match(rest, source.end())
            return [(actor, card)] if card else []
        if self.ATTACKED not in rest:
            return []
        shown = []
        for line in (actor + rest).split("\n"):
            defender = self.actor_of(line, match.players)
            if defender is None:
                continue
            tail = line[len(defender):]
            target = CARD_RE.match(tail, 3) if tail.startswith("'s ") else None
            at = target.end() if target else 0
            if not tail.startswith(self.ATTACKED, at):
                continue
            attacking = game.active or match.other(defender)
            shown += [(attacking, card) for card in self.card_list(tail, at + len(self.ATTACKED))]
            if target:
                shown.append((defender, target))
        return shown

    @classmethod
    def blockers(cls, entry):
        """The cards blocking, for an entry of lines like "@[Forest@:...@]
        blocks @[...@]."; [] for any other."""
        found = []
        for line in entry.split("\n"):
            card = CARD_RE.match(line)
            if card and line.startswith(cls.BLOCKS, card.end()):
                found.append(card)
        return found

    @classmethod
    def card_list(cls, text, at):
        """The cards named one after another in text from at: "@[A@]",
        "@[A@] and @[B@]" or "@[A@], @[B@], and @[C@]"."""
        cards = []
        card = CARD_RE.match(text, at)
        while card:
            cards.append(card)
            gap = cls.LIST_GAP_RE.match(text, card.end())
            card = CARD_RE.match(text, gap.end()) if gap else None
        return cards

    @staticmethod
    def infer_missing_results(match):
        """Fill in games that ended without a logged result, where the log
        still shows who won."""
        games = match.games
        for i, g in enumerate(games):
            if g.winner is not None:
                continue
            nxt = games[i + 1] if i + 1 < len(games) else None
            if nxt is not None:  # the loser of a game picks play/draw for the next one
                g.set_result(match.other(nxt.chooser), nxt.chooser, "lost",
                             "loser picks play/draw for the next game")
            elif g.last and g.last[1].startswith(" is being attacked"):
                g.set_result(match.other(g.last[0]), g.last[0], "lost",
                             "log ends while they were being attacked")
            elif (g.last and "triggered ability from" in g.last[1]
                  and "Thassa's Oracle" in g.last[1]):
                g.set_result(g.last[0], g.last[0], "won", "Thassa's Oracle trigger")

    @staticmethod
    def actor_of(entry, names):
        """The player whose name starts this entry (names sorted longest first)."""
        for name in names:
            if entry.startswith(name):
                nxt = entry[len(name):len(name) + 1]
                if not nxt or not (nxt.isalnum() or nxt == "_"):
                    return name
        return None

    @classmethod
    def to_int(cls, word):
        word = word.lower()
        return int(word) if word.isdigit() else cls.NUMBER_WORDS.get(word)

    @staticmethod
    def end_reason(rest):
        """If this entry ends the game, how; otherwise ''."""
        if rest.startswith(" wins the game"):
            return "won"
        if rest.startswith(" has conceded"):
            return "conceded"
        if rest.startswith(" has lost the game"):
            return "lost (disconnected/timed out)" if "disconnect" in rest else "lost"
        if rest.startswith((" loses because", " loses the game")):
            return "decked" if "drawing a card" in rest else "lost"
        if rest.startswith((" has run out of time", " ran out of time", " has timed out")):
            return "timed out"
        return ""
