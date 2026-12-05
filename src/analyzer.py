"""Game analysis with Stockfish. Separate from playing.

Why a different class from Engine?
  Playing:  limit strength (Elo / Skill), 1 best move, fixed time per move.
  Analysis: FULL strength always, MultiPV (top N moves), depth-based,
            show score + WDL + best line. No Elo limit, ever.

Usage:
    from src.analyzer import Analyzer
    import chess

    analyzer = Analyzer(depth=18, multipv=3)
    result = analyzer.analyze(chess.Board())
    print(result["score"], result["best_move"], result["pv"])
    analyzer.quit()
"""
from __future__ import annotations

from src.download import ensure_stockfish

import chess
import chess.engine
import math
import os
import threading
from pathlib import Path
from typing import Any, Literal, Optional, TypedDict, Union

# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

#: (eco, name), e.g. ("C60", "Ruy Lopez")
OpeningInfo = tuple[str, str]

ClassificationName = Literal[
    "Book", "Best", "Excellent", "Good", "Inaccuracy", "Mistake", "Blunder",
    "Great", "Brilliant", "Miss", "Forced", "Illegal",
]

class WDL(TypedDict):
    win: float
    draw: float
    loss: float

class AnalysisLine(TypedDict, total=False):
    multipv: int
    best_move: Optional[str]
    pv: list[str]
    depth: Optional[int]
    score_cp: Optional[int]
    score: Optional[str]
    wdl: Optional[WDL]

class AnalysisResult(TypedDict):
    fen: str
    turn: Literal["white", "black"]
    best_move: Optional[str]
    lines: list[AnalysisLine]
    score: Optional[str]
    score_cp: Optional[int]

class ClassificationResult(TypedDict, total=False):
    move: str
    classification: ClassificationName
    cp_loss: int
    win_prob_loss: float
    best_move: Optional[str]
    best_cp: int
    after_cp: int
    opening: Optional[str]
    eco: Optional[str]
    ply: int
    turn: Literal["white", "black"]

# python-chess info dicts are untyped, keep them as Any
InfoDict = dict[str, Any]
EngineOption = Any  # chess.engine.Option


class OpeningBook:
    """Your openings_fen.tsv: eco, name, fen, polyglot_key.

    Lookup is by FEN without move counters (first 4 fields only),
    because halfmove / fullmove numbers vary but the position is the same.
    A move is Book if the position AFTER the move is in this book.
    """

    by_fen: dict[str, OpeningInfo]
    path: Optional[Path]

    def __init__(self, tsv_path: Optional[Union[str, Path]] = None) -> None:
        self.by_fen = {}
        if tsv_path is None:
            here: Path = Path(__file__).resolve().parent
            candidates: list[Path] = [
                here.parent / "openings_fen.tsv",
                here / "openings_fen.tsv",
                here.parent / "resources" / "openings_fen.tsv",
                here.parent / "database" / "openings_fen.tsv",
                here.parent / "data" / "openings_fen.tsv",
                here.parent / "assets" / "openings_fen.tsv",
                here / "database" / "openings_fen.tsv",
            ]
            for cand in candidates:
                if cand.exists():
                    tsv_path = cand
                    break
        self.path = Path(tsv_path) if tsv_path else None
        if self.path and self.path.exists():
            self._load(self.path)
        else:
            print(f"WARNING: openings_fen.tsv NOT FOUND at {self.path}.")
            print("  Put it in C:\\Users\\abdul\\Chess\\database\\openings_fen.tsv")
            print("  or pass it explicitly: Analyzer(opening_book_path='path/to/openings_fen.tsv')")
            print("  Book detection is OFF until the file is found.")

    @staticmethod
    def _normalize(fen: str) -> str:
        # Drop halfmove + fullmove, AND force en-passant to '-'.
        # python-chess gives 'e3' after 1.e4, your TSV gives '-'.
        parts: list[str] = fen.split()
        if len(parts) >= 4:
            parts[3] = "-"
        return " ".join(parts[:4])

    def _load(self, path: Path) -> None:
        import csv
        with open(path, encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            for row in reader:
                fen: str = row.get("fen", "")
                if not fen:
                    continue
                self.by_fen[self._normalize(fen)] = (row.get("eco", ""), row.get("name", ""))
        print(f"Opening book loaded: {len(self.by_fen)} positions from {path}")

    def lookup(self, board: chess.Board) -> Optional[OpeningInfo]:
        """Return (eco, name) if board position is in book, else None."""
        return self.by_fen.get(self._normalize(board.fen()))

    def is_book_move(
        self, board_before: chess.Board, played_uci: str
    ) -> tuple[bool, Optional[OpeningInfo]]:
        """True if the position AFTER played_uci is a known opening position."""
        try:
            after: chess.Board = board_before.copy()
            after.push_uci(played_uci)
        except ValueError:
            return False, None
        hit: Optional[OpeningInfo] = self.lookup(after)
        if hit:
            return True, hit
        return False, None


class Analyzer:
    """Full-strength Stockfish analysis + move classification."""

    engine: chess.engine.SimpleEngine
    book: OpeningBook
    name: str
    depth: int
    multipv: int
    _options: Any

    def __init__(
        self,
        depth: int = 18,
        multipv: int = 3,
        threads: Optional[int] = None,
        hash_mb: Optional[int] = None,
        download_thread: Optional[threading.Thread] = None,
        opening_book: Optional[OpeningBook] = None,
        opening_book_path: Optional[Union[str, Path]] = None,
    ) -> None:
        if opening_book is not None:
            self.book = opening_book
        else:
            self.book = OpeningBook(opening_book_path)

        if download_thread is not None:
            download_thread.join()
            stockfish_path: Path = Path(__file__).resolve().parent.parent / "applications" / "stockfish.exe"
        else:
            stockfish_path = ensure_stockfish()

        self.engine = chess.engine.SimpleEngine.popen_uci(str(stockfish_path))
        self._options = self.engine.options
        self.name = self.engine.id.get("name", "Stockfish")

        # Analysis is ALWAYS full strength.
        config: dict[str, Union[bool, int]] = {"UCI_LimitStrength": False}
        if "Skill Level" in self._options:
            config["Skill Level"] = int(self._options["Skill Level"].max)
        if "UCI_ShowWDL" in self._options:
            config["UCI_ShowWDL"] = True
        # MultiPV is NOT configured: python-chess manages it.
        # Passed per-search to analyse(multipv=...).
        if threads is not None and "Threads" in self._options:
            config["Threads"] = self._clamp(threads, self._options["Threads"])
        elif "Threads" in self._options:
            default_threads: int = int(self._options["Threads"].default or 1)
            config["Threads"] = min(default_threads, os.cpu_count() or default_threads)
        if hash_mb is not None and "Hash" in self._options:
            config["Hash"] = self._clamp(hash_mb, self._options["Hash"])
        elif "Hash" in self._options:
            config["Hash"] = int(self._options["Hash"].default)

        self.engine.configure(config)
        self.depth = depth
        self.multipv = multipv

    # --- helpers ---
    @staticmethod
    def _clamp(value: int, opt: EngineOption) -> int:
        if opt is None:
            return value
        if opt.min is not None:
            value = max(int(opt.min), value)
        if opt.max is not None:
            value = min(int(opt.max), value)
        return int(value)

    @staticmethod
    def _cp_to_win_prob(cp: Optional[int]) -> float:
        """cp from mover's POV -> win probability. Lichess formula."""
        if cp is None:
            return 0.5
        cp = max(-10000, min(10000, cp))
        return 0.5 + 0.5 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)

    @staticmethod
    def _score_to_cp(score: Optional[chess.engine.Score]) -> int:
        if score is None:
            return 0
        if score.is_mate():
            mate: int = int(score.mate() or 0)
            return (10000 - abs(mate) * 10) * (1 if mate > 0 else -1)
        return int(score.score())

    def _analyse_for_classification(
        self, board: chess.Board, depth: Optional[int] = None
    ) -> tuple[int, int, Optional[str], Optional[str]]:
        """Return (best_cp, second_cp, best_move, second_move) from side-to-move POV."""
        d: int = self.depth if depth is None else depth
        raw: Any = self.engine.analyse(board, chess.engine.Limit(depth=d), multipv=2)
        infos: list[InfoDict] = raw if isinstance(raw, list) else [raw]
        infos = [e for e in infos if "pv" in e and e["pv"]]
        if not infos:
            return 0, 0, None, None
        infos.sort(key=lambda e: int(e.get("multipv", 1)))

        def cp_of(entry: InfoDict) -> int:
            s: Optional[chess.engine.Score] = entry.get("score")
            return self._score_to_cp(s.pov(board.turn)) if s is not None else 0

        best: InfoDict = infos[0]
        second: InfoDict = infos[1] if len(infos) > 1 else infos[0]
        best_pv: list[chess.Move] = list(best["pv"])
        second_pv: list[chess.Move] = list(second.get("pv") or [])
        return (
            cp_of(best),
            cp_of(second),
            best_pv[0].uci() if best_pv else None,
            second_pv[0].uci() if second_pv else None,
        )

    @staticmethod
    def _wdl(entry: InfoDict) -> Optional[WDL]:
        wdl: Any = entry.get("wdl")
        if wdl is None:
            return None
        return {"win": float(wdl.win()), "draw": float(wdl.draw()), "loss": float(wdl.loss())}

    # --- core API ---
    def analyze(
        self,
        board: chess.Board,
        depth: Optional[int] = None,
        multipv: Optional[int] = None,
        time: Optional[float] = None,
    ) -> AnalysisResult:
        """Analyse ONE position. depth for reproducible results, time for a time cap."""
        d: int = self.depth if depth is None else depth
        mp: int = self.multipv if multipv is None else multipv
        self.multipv = mp
        limit: chess.engine.Limit = (
            chess.engine.Limit(time=time) if time is not None else chess.engine.Limit(depth=d)
        )
        raw: Any = self.engine.analyse(board, limit, multipv=mp)
        infos: list[InfoDict] = raw if isinstance(raw, list) else [raw]
        lines: list[AnalysisLine] = []
        for entry in infos:
            if "pv" not in entry:
                continue
            pv: list[chess.Move] = list(entry["pv"])
            score: Optional[chess.engine.Score] = entry.get("score")
            score_cp: Optional[int] = (
                self._score_to_cp(score.pov(board.turn)) if score is not None else None
            )
            lines.append({
                "multipv": int(entry.get("multipv", 1)),
                "best_move": pv[0].uci() if pv else None,
                "pv": [m.uci() for m in pv],
                "depth": entry.get("depth"),
                "score_cp": score_cp,
                "score": str(score.pov(board.turn)) if score is not None else None,
                "wdl": self._wdl(entry),
            })
        lines.sort(key=lambda x: int(x.get("multipv", 1)))
        first: AnalysisLine = lines[0] if lines else {}
        return {
            "fen": board.fen(),
            "turn": "white" if board.turn else "black",
            "best_move": first.get("best_move"),
            "lines": lines,
            "score": first.get("score"),
            "score_cp": first.get("score_cp"),
        }

    def evaluate(self, board: chess.Board, depth: Optional[int] = None) -> Optional[int]:
        """+100 = White up by 1 pawn, -100 = Black up by 1."""
        return self.analyze(board, depth=depth, multipv=1)["score_cp"]

    def analyze_game(
        self, moves: list[str], depth: Optional[int] = None
    ) -> list[AnalysisResult]:
        """One AnalysisResult per position, AFTER each move (plus start)."""
        board: chess.Board = chess.Board()
        results: list[AnalysisResult] = [self.analyze(board, depth=depth)]
        for uci in moves:
            board.push_uci(uci)
            results.append(self.analyze(board, depth=depth))
        return results

    # --- classification ---
    def classify_move(
        self,
        board: chess.Board,
        played_uci: str,
        depth: Optional[int] = None,
        is_book: Optional[bool] = None,
        prev_win_prob_swing: Optional[float] = None,
    ) -> ClassificationResult:
        """Classify ONE move. Book is checked automatically against openings_fen.tsv."""
        opening: Optional[OpeningInfo] = None
        if is_book is None:
            is_book, opening = self.book.is_book_move(board, played_uci)
        if is_book:
            return {
                "move": played_uci, "classification": "Book",
                "cp_loss": 0, "win_prob_loss": 0,
                "opening": opening[1] if opening else None,
                "eco": opening[0] if opening else None,
            }

        legal: list[chess.Move] = list(board.legal_moves)
        if len(legal) == 1:
            return {"move": played_uci, "classification": "Forced", "cp_loss": 0, "win_prob_loss": 0}

        best_cp, second_cp, best_move, _ = self._analyse_for_classification(board, depth)
        board_after: chess.Board = board.copy()
        try:
            board_after.push_uci(played_uci)
        except ValueError:
            return {"move": played_uci, "classification": "Illegal", "cp_loss": 0, "win_prob_loss": 0}

        after_cp_opp, _, _, _ = self._analyse_for_classification(board_after, depth)
        after_cp: int = -after_cp_opp
        win_prob_loss: float = self._cp_to_win_prob(best_cp) - self._cp_to_win_prob(after_cp)
        cp_loss: int = best_cp - after_cp
        is_best: bool = played_uci == best_move

        if (
            prev_win_prob_swing is not None
            and prev_win_prob_swing >= 0.20
            and win_prob_loss >= 0.15
            and not is_best
        ):
            return {"move": played_uci, "classification": "Miss",
                    "cp_loss": cp_loss, "win_prob_loss": round(win_prob_loss, 3),
                    "best_move": best_move, "best_cp": best_cp, "after_cp": after_cp}

        if is_best and self._is_sacrifice(board, played_uci, board_after) and after_cp > -50:
            return {"move": played_uci, "classification": "Brilliant",
                    "cp_loss": cp_loss, "win_prob_loss": round(win_prob_loss, 3),
                    "best_move": best_move, "best_cp": best_cp, "after_cp": after_cp}

        gap: float = self._cp_to_win_prob(best_cp) - self._cp_to_win_prob(second_cp)
        if is_best and gap >= 0.20 and len(legal) > 1:
            return {"move": played_uci, "classification": "Great",
                    "cp_loss": cp_loss, "win_prob_loss": round(win_prob_loss, 3),
                    "best_move": best_move, "best_cp": best_cp, "after_cp": after_cp}

        classification: ClassificationName
        if is_best:
            classification = "Best"
        elif win_prob_loss <= 0.03:
            classification = "Excellent"
        elif win_prob_loss <= 0.08:
            classification = "Good"
        elif win_prob_loss <= 0.15:
            classification = "Inaccuracy"
        elif win_prob_loss <= 0.30:
            classification = "Mistake"
        else:
            classification = "Blunder"

        return {"move": played_uci, "classification": classification,
                "cp_loss": cp_loss, "win_prob_loss": round(win_prob_loss, 3),
                "best_move": best_move, "best_cp": best_cp, "after_cp": after_cp}

    @staticmethod
    def _is_sacrifice(
        board_before: chess.Board, played_uci: str, board_after: chess.Board
    ) -> bool:
        """True if moved piece can now be captured by a cheaper piece."""
        values: dict[int, int] = {
            chess.PAWN: 100, chess.KNIGHT: 300, chess.BISHOP: 300,
            chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0,
        }
        try:
            move: chess.Move = chess.Move.from_uci(played_uci)
        except ValueError:
            return False
        if board_before.is_capture(move):
            return False
        moved_piece: Optional[chess.Piece] = board_after.piece_at(move.to_square)
        if moved_piece is None or moved_piece.piece_type == chess.KING:
            return False
        for cap in board_after.legal_moves:
            if cap.to_square == move.to_square and board_after.is_capture(cap):
                capturer: Optional[chess.Piece] = board_after.piece_at(cap.from_square)
                if capturer and values[capturer.piece_type] < values[moved_piece.piece_type]:
                    return True
        return False

    def classify_game(
        self, moves: list[str], depth: Optional[int] = None
    ) -> list[ClassificationResult]:
        """Classify a whole game. moves = ['e2e4', 'e7e5', ...]"""
        board: chess.Board = chess.Board()
        results: list[ClassificationResult] = []
        prev_swing: Optional[float] = None
        for i, uci in enumerate(moves):
            r: ClassificationResult = self.classify_move(
                board, uci, depth=depth, prev_win_prob_swing=prev_swing
            )
            r["ply"] = i
            r["turn"] = "white" if board.turn else "black"
            results.append(r)
            if r["classification"] in ("Mistake", "Blunder", "Inaccuracy"):
                prev_swing = float(r.get("win_prob_loss", 0))
            else:
                prev_swing = None
            board.push_uci(uci)
        return results

    def quit(self) -> None:
        self.engine.quit()

    def __enter__(self) -> "Analyzer":
        return self

    def __exit__(self, *args: Any) -> None:
        self.quit()
