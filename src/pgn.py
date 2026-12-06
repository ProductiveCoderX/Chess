"""PGN + Chess.com history -> Analyzer.

pip install chessdotcom python-chess

PGN:
  - normal game: start_fen=None -> analyzer uses startpos
  - custom game: [SetUp "1"] + [FEN "..."] -> start_fen=FEN -> analyzer uses that FEN
  - moves returned as UCI strings, ready for classify_game()

Chess.com (chessdotcom module):
  - player profile / stats
  - games by month / archive list / all games in a range
  - each game -> {moves_uci, start_fen, headers, pgn_text} ready for Analyzer
"""
import chess
import chess.pgn
import io
from typing import Any, Optional

try:
    import chessdotcom as chesscom
except ImportError:
    chesscom = None


class PGN:
    def __init__(self):
        self.pgn: Optional[chess.pgn.Game] = None
        self.headers: dict = {}
        self.start_fen: Optional[str] = None

    def load_game(self, game: str):
        """Backwards-compat: returns list[Move] like before."""
        with open(game) as file:
            self.pgn = chess.pgn.read_game(file)
        self._after_load()
        return [m for m in self.pgn.mainline_moves()]

    def load_game_full(self, game: str) -> dict[str, Any]:
        """New: everything classify_game() needs in one dict."""
        self.load_game(game)
        return self.to_dict()

    def load_pgn_text(self, pgn_text: str) -> dict[str, Any]:
        self.pgn = chess.pgn.read_game(io.StringIO(pgn_text))
        self._after_load()
        return self.to_dict()

    def _after_load(self):
        if self.pgn is None:
            self.headers, self.start_fen = {}, None
            return
        self.headers = dict(self.pgn.headers)
        # Only trust FEN if SetUp=1, otherwise it's startpos
        self.start_fen = self.headers.get("FEN") if self.headers.get("SetUp") == "1" else None

    def to_dict(self) -> dict[str, Any]:
        moves = [m for m in self.pgn.mainline_moves()] if self.pgn else []
        return {
            "moves": moves,                              # list[Move]
            "moves_uci": [m.uci() for m in moves],       # ["e2e4", ...] -> classify_game()
            "start_fen": self.start_fen,                 # None or FEN -> classify_game(start_fen=...)
            "headers": self.headers,                     # White, Black, Result, Event...
            "result": self.headers.get("Result"),
            "white": self.headers.get("White"),
            "black": self.headers.get("Black"),
        }

    def to_analyzer_args(self) -> tuple[list[str], Optional[str]]:
        """Direct: moves_uci, start_fen = pgn.to_analyzer_args()"""
        d = self.to_dict()
        return d["moves_uci"], d["start_fen"]


# ---------------------------------------------------------------- Chess.com
class ChessCom:
    """Wraps `chessdotcom` module. All methods return plain dicts / lists.

    Usage:
        cc = ChessCom()
        print(cc.profile("Hikaru"))
        games = cc.games_by_month("Hikaru", 2026, 11)  # list of game dicts
        first = games[0]
        analyzer.classify_game(first["moves_uci"], start_fen=first["start_fen"])
    """
    def __init__(self, user_agent="ChessApp/1.0 (productivecoderx)"):
        if chesscom is None:
            raise ImportError("pip install chessdotcom")
        chesscom.Client.request_config["headers"]["User-Agent"] = user_agent
        # chessdotcom needs a User-Agent; it sets a default, override if you want:
        # chesscom.Client.request_config["headers"]["User-Agent"] = "ChessApp/1.0 (contact)"

    # --- player ---
    def profile(self, username: str) -> dict:
        return chesscom.get_player_profile(username).json.get("player", {})

    def stats(self, username: str) -> dict:
        return chesscom.get_player_stats(username).json.get("stats", {})

    def is_titled(self, username: str) -> bool:
        return bool(self.profile(username).get("title"))

    def archives(self, username: str) -> list[str]:
        """['https://api.chess.com/pub/player/Hikaru/games/2026/11', ...]"""
        return chesscom.get_player_game_archives(username).json.get("archives", [])

    # --- games ---
    def games_by_month(self, username: str, year: int, month: int) -> list[dict[str, Any]]:
        resp = chesscom.get_player_games_by_month(username, year, month)
        return [self._game_to_dict(g) for g in resp.json.get("games", [])]

    def games_by_url(self, archive_url: str) -> list[dict[str, Any]]:
        # chessdotcom has NO get_player_games_by_url - parse year/month from URL
        # e.g. .../games/2026/12 -> get_player_games_by_month(username, 2026, 12)
        parts = archive_url.rstrip("/").split("/")
        year, month = int(parts[-2]), int(parts[-1])
        username = parts[-4]  # .../player/<username>/games/<year>/<month>
        return self.games_by_month(username, year, month)

    def all_games(self, username: str, year_from: int = 2026, month_from: int = 1,
                  year_to: Optional[int] = None, month_to: Optional[int] = None) -> list[dict[str, Any]]:
        """All games from year_from/month_from up to year_to/month_to (inclusive)."""
        import datetime
        now = datetime.datetime.now()
        year_to = year_to or now.year
        month_to = month_to or now.month
        out: list[dict[str, Any]] = []
        y, m = year_from, month_from
        while (y, m) <= (year_to, month_to):
            out.extend(self.games_by_month(username, y, m))
            m += 1
            if m > 12:
                m, y = 1, y + 1
        return out

    def titled_players(self, title: str = "GM") -> list[str]:
        """title: GM, IM, FM, WGM, WIM..."""
        return chesscom.get_titled_players(title).json.get("players", [])

    def leaderboard(self) -> dict:
        return chesscom.get_leaderboards().json.get("leaderboards", {})

    # --- conversion: Chess.com game json -> Analyzer-ready dict ---
    @staticmethod
    def _game_to_dict(g: dict) -> dict[str, Any]:
        pgn_text = g.get("pgn", "")
        pgn_obj = PGN()
        parsed = pgn_obj.load_pgn_text(pgn_text) if pgn_text else {"moves_uci": [], "start_fen": None, "headers": {}}
        return {
            "url": g.get("url"),
            "pgn": pgn_text,
            "moves_uci": parsed["moves_uci"],
            "start_fen": parsed["start_fen"],  # Chess.com games are startpos, so None
            "headers": parsed["headers"],
            "white": g.get("white", {}),
            "black": g.get("black", {}),
            "result": g.get("white", {}).get("result"),
            "time_class": g.get("time_class"),
            "time_control": g.get("time_control"),
            "rated": g.get("rated"),
            "fen": g.get("fen"),  # final position FEN
            "end_time": g.get("end_time"),
        }
