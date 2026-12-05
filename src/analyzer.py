"""Game analysis with Stockfish. Separate from playing."""
from __future__ import annotations
import chess
import chess.engine
import math
import os
from pathlib import Path
from typing import Any, Callable, Iterator, Literal, Optional, TypedDict, Union

OpeningInfo = tuple[str, str]
ClassificationName = Literal["Book","Best","Excellent","Good","Inaccuracy","Mistake","Blunder","Great","Brilliant","Miss","Forced","Illegal"]

def _hex_to_rgb(hex_code: str) -> tuple[int, int, int]:
    h: str = hex_code.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

class Classification(str):
    """A classification that IS a plain string, plus color + symbol."""
    _STYLE: dict[str, tuple[str, str]] = {
        "Brilliant":  ("#26c2a3", "!!"),
        "Great":      ("#749bbf", "!"),
        "Best":       ("#81b64c", ""),
        "Excellent":  ("#81b64c", ""),
        "Good":       ("#95b776", ""),
        "Book":       ("#d5a47d", ""),
        "Inaccuracy": ("#f7c631", "?!"),
        "Mistake":    ("#ffa459", "?"),
        "Miss":       ("#ff7769", "?"),
        "Blunder":    ("#fa412d", "??"),
        "Forced":     ("#81b64c", ""),
        "Illegal":    ("#fa412d", ""),
    }
    def __new__(cls, value: str) -> "Classification":
        if value not in cls._STYLE:
            raise ValueError(f"Unknown classification: {value!r}")
        return super().__new__(cls, value)
    @property
    def hex(self) -> str:
        return self._STYLE[str(self)][0]
    @property
    def symbol(self) -> str:
        return self._STYLE[str(self)][1]
    @property
    def ansi(self) -> str:
        r, g, b = _hex_to_rgb(self.hex)
        return f"\x1b[38;2;{r};{g};{b}m"
    def colored(self, text: Optional[str] = None) -> str:
        return f"{self.ansi}{text if text is not None else str(self)}\x1b[0m"
    def with_symbol(self) -> str:
        return f"{self} {self.symbol}".strip()
    def colored_with_symbol(self) -> str:
        return self.colored(self.with_symbol())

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
    classification: Classification
    cp_loss: int
    win_prob_loss: float
    best_move: Optional[str]
    best_cp: int
    after_cp: int
    opening: Optional[str]
    eco: Optional[str]
    ply: int
    turn: Literal["white", "black"]
InfoDict = dict[str, Any]
EngineOption = Any

def _board_after_illegal(board: chess.Board) -> chess.Board:
    """Return a FRESH board after an illegal move: same position, turn flipped.

    Why a fresh board, not board.turn = not board.turn?
    python-chess sends Stockfish `position startpos moves <move_stack>`.
    After 14 real moves, move_stack says White to move. Flipping only
    board.turn makes FEN say Black, but move_stack still says White.
    Stockfish then gets White-to-move, returns White PV (c2c3), and
    python-chess crashes parsing it on the Black board.
    A fresh Board(flipped_fen) has an empty move_stack, so python-chess
    sends `position fen <flipped_fen>` with no moves — Stockfish gets
    the correct turn. Position unchanged, only turn / clocks advance.
    """
    parts: list[str] = board.fen().split()
    # parts: [pieces, turn, castling, ep, halfmove, fullmove]
    was_black: bool = parts[1] == "b"
    parts[1] = "w" if was_black else "b"
    parts[3] = "-"  # en-passant gone after a skipped ply
    parts[4] = str(int(parts[4]) + 1)  # halfmove clock
    if was_black:
        parts[5] = str(int(parts[5]) + 1)  # fullmove after Black's ply
    return chess.Board(" ".join(parts))

class OpeningBook:
    by_fen: dict[str, OpeningInfo]
    path: Optional[Path]
    def __init__(self, tsv_path: Optional[Union[str, Path]] = None) -> None:
        self.by_fen = {}
        if tsv_path is None:
            here: Path = Path(__file__).resolve().parent
            candidates: list[Path] = [here.parent / "openings_fen.tsv", here / "openings_fen.tsv", here.parent / "resources" / "openings_fen.tsv", here.parent / "database" / "openings_fen.tsv", here.parent / "data" / "openings_fen.tsv", here.parent / "assets" / "openings_fen.tsv", here / "database" / "openings_fen.tsv"]
            for cand in candidates:
                if cand.exists():
                    tsv_path = cand
                    break
        self.path = Path(tsv_path) if tsv_path else None
        if self.path and self.path.exists():
            self._load(self.path)
        else:
            print(f"WARNING: openings_fen.tsv NOT FOUND at {self.path}.")
            print("  Put it in database/openings_fen.tsv or pass opening_book_path explicitly.")
    @staticmethod
    def _normalize(fen: str) -> str:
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
        return self.by_fen.get(self._normalize(board.fen()))
    def is_book_move(self, board_before: chess.Board, played_uci: str) -> tuple[bool, Optional[OpeningInfo]]:
        try:
            after: chess.Board = board_before.copy()
            after.push_uci(played_uci)
        except ValueError:
            return False, None
        hit: Optional[OpeningInfo] = self.lookup(after)
        return (True, hit) if hit else (False, None)

class Analyzer:
    engine: chess.engine.SimpleEngine
    book: OpeningBook
    name: str
    depth: int
    multipv: int
    _options: Any
    def __init__(self, depth: int = 16, multipv: int = 3, threads: Optional[int] = None, hash_mb: Optional[int] = None, stockfish_path: Optional[Union[str, Path]] = None, opening_book: Optional[OpeningBook] = None, opening_book_path: Optional[Union[str, Path]] = None) -> None:
        # NO download logic here. Analyzer only uses existing engine.
        if opening_book is not None:
            self.book = opening_book
        else:
            self.book = OpeningBook(opening_book_path)
        if stockfish_path is None:
            stockfish_path = Path(__file__).resolve().parent.parent / "applications" / "stockfish.exe"
        stockfish_path = Path(stockfish_path)
        if not stockfish_path.exists():
            raise FileNotFoundError(f"Stockfish not found at {stockfish_path}.\nRun the downloader first: python -m src.download\nAnalyzer never downloads.")
        self.engine = chess.engine.SimpleEngine.popen_uci(str(stockfish_path))
        self._options = self.engine.options
        self.name = self.engine.id.get("name", "Stockfish")
        self._analysis_cache: dict[tuple[str, int], tuple[int, int, Optional[str], Optional[str]]] = {}
        config: dict[str, Union[bool, int]] = {"UCI_LimitStrength": False}
        if "Skill Level" in self._options:
            config["Skill Level"] = int(self._options["Skill Level"].max)
        if "UCI_ShowWDL" in self._options:
            config["UCI_ShowWDL"] = True
        if threads is not None and "Threads" in self._options:
            config["Threads"] = self._clamp(threads, self._options["Threads"])
        elif "Threads" in self._options:
            config["Threads"] = self._clamp(os.cpu_count() or 1, self._options["Threads"])
        if hash_mb is not None and "Hash" in self._options:
            config["Hash"] = self._clamp(hash_mb, self._options["Hash"])
        elif "Hash" in self._options:
            wanted_hash: int = 1024 if depth >= 18 else 512
            config["Hash"] = self._clamp(wanted_hash, self._options["Hash"])
        self.engine.configure(config)
        self.depth = depth
        self.multipv = multipv
    @staticmethod
    def recommended_threads() -> int:
        return max(1, min(16, os.cpu_count() or 1))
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
    def _analyse_for_classification(self, board: chess.Board, depth: Optional[int] = None) -> tuple[int, int, Optional[str], Optional[str]]:
        d: int = self.depth if depth is None else depth
        key: tuple[str, int] = (board.fen(), d)
        cached = self._analysis_cache.get(key)
        if cached is not None:
            return cached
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
        result: tuple[int, int, Optional[str], Optional[str]] = (cp_of(best), cp_of(second), best_pv[0].uci() if best_pv else None, second_pv[0].uci() if second_pv else None)
        self._analysis_cache[key] = result
        return result
    @staticmethod
    def _wdl(entry: InfoDict) -> Optional[WDL]:
        wdl: Any = entry.get("wdl")
        if wdl is None:
            return None
        return {"win": float(wdl.win()), "draw": float(wdl.draw()), "loss": float(wdl.loss())}
    def analyze(self, board: chess.Board, depth: Optional[int] = None, multipv: Optional[int] = None, time: Optional[float] = None) -> AnalysisResult:
        d: int = self.depth if depth is None else depth
        mp: int = self.multipv if multipv is None else multipv
        self.multipv = mp
        limit: chess.engine.Limit = chess.engine.Limit(time=time) if time is not None else chess.engine.Limit(depth=d)
        raw: Any = self.engine.analyse(board, limit, multipv=mp)
        infos: list[InfoDict] = raw if isinstance(raw, list) else [raw]
        lines: list[AnalysisLine] = []
        for entry in infos:
            if "pv" not in entry:
                continue
            pv: list[chess.Move] = list(entry["pv"])
            score: Optional[chess.engine.Score] = entry.get("score")
            score_cp: Optional[int] = self._score_to_cp(score.pov(board.turn)) if score is not None else None
            lines.append({"multipv": int(entry.get("multipv", 1)), "best_move": pv[0].uci() if pv else None, "pv": [m.uci() for m in pv], "depth": entry.get("depth"), "score_cp": score_cp, "score": str(score.pov(board.turn)) if score is not None else None, "wdl": self._wdl(entry)})
        lines.sort(key=lambda x: int(x.get("multipv", 1)))
        first: AnalysisLine = lines[0] if lines else {}
        return {"fen": board.fen(), "turn": "white" if board.turn else "black", "best_move": first.get("best_move"), "lines": lines, "score": first.get("score"), "score_cp": first.get("score_cp")}
    def evaluate(self, board: chess.Board, depth: Optional[int] = None) -> Optional[int]:
        return self.analyze(board, depth=depth, multipv=1)["score_cp"]
    def analyze_game(self, moves: list[str], depth: Optional[int] = None) -> list[AnalysisResult]:
        board: chess.Board = chess.Board()
        results: list[AnalysisResult] = [self.analyze(board, depth=depth)]
        for uci in moves:
            try:
                board.push_uci(uci)
            except (ValueError, chess.IllegalMoveError):
                board = _board_after_illegal(board)
                continue
            results.append(self.analyze(board, depth=depth))
        return results
    def classify_move(self, board: chess.Board, played_uci: str, depth: Optional[int] = None, is_book: Optional[bool] = None, prev_win_prob_swing: Optional[float] = None) -> ClassificationResult:
        opening: Optional[OpeningInfo] = None
        if is_book is None:
            is_book, opening = self.book.is_book_move(board, played_uci)
        before_opening: Optional[OpeningInfo] = self.book.lookup(board)
        fallback_opening: Optional[str] = before_opening[1] if before_opening else None
        fallback_eco: Optional[str] = before_opening[0] if before_opening else None
        if is_book:
            return {"move": played_uci, "classification": Classification("Book"), "cp_loss": 0, "win_prob_loss": 0, "opening": opening[1] if opening else None, "eco": opening[0] if opening else None}
        legal: list[chess.Move] = list(board.legal_moves)
        if len(legal) == 1:
            return {"move": played_uci, "classification": Classification("Forced"), "cp_loss": 0, "win_prob_loss": 0, "opening": fallback_opening, "eco": fallback_eco}
        best_cp, second_cp, best_move, _ = self._analyse_for_classification(board, depth)
        is_best: bool = played_uci == best_move
        board_after: chess.Board = board.copy()
        try:
            board_after.push_uci(played_uci)
        except ValueError:
            return {"move": played_uci, "classification": Classification("Illegal"), "cp_loss": 0, "win_prob_loss": 0, "opening": fallback_opening, "eco": fallback_eco}
        if is_best:
            after_cp = best_cp
            cp_loss = 0
            win_prob_loss = 0.0
        else:
            after_cp_opp, _, _, _ = self._analyse_for_classification(board_after, depth)
            after_cp = -after_cp_opp
            win_prob_loss = self._cp_to_win_prob(best_cp) - self._cp_to_win_prob(after_cp)
            cp_loss = best_cp - after_cp
        if prev_win_prob_swing is not None and prev_win_prob_swing >= 0.20 and win_prob_loss >= 0.15 and not is_best:
            return {"move": played_uci, "classification": Classification("Miss"), "cp_loss": cp_loss, "win_prob_loss": round(win_prob_loss, 3), "best_move": best_move, "best_cp": best_cp, "after_cp": after_cp, "opening": fallback_opening, "eco": fallback_eco}
        if is_best and self._is_sacrifice(board, played_uci, board_after) and after_cp > -50:
            return {"move": played_uci, "classification": Classification("Brilliant"), "cp_loss": cp_loss, "win_prob_loss": round(win_prob_loss, 3), "best_move": best_move, "best_cp": best_cp, "after_cp": after_cp, "opening": fallback_opening, "eco": fallback_eco}
        gap: float = self._cp_to_win_prob(best_cp) - self._cp_to_win_prob(second_cp)
        if is_best and gap >= 0.20 and len(legal) > 1:
            return {"move": played_uci, "classification": Classification("Great"), "cp_loss": cp_loss, "win_prob_loss": round(win_prob_loss, 3), "best_move": best_move, "best_cp": best_cp, "after_cp": after_cp, "opening": fallback_opening, "eco": fallback_eco}
        classification: str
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
        return {"move": played_uci, "classification": Classification(classification), "cp_loss": cp_loss, "win_prob_loss": round(win_prob_loss, 3), "best_move": best_move, "best_cp": best_cp, "after_cp": after_cp, "opening": fallback_opening, "eco": fallback_eco}
    @staticmethod
    def _is_sacrifice(board_before: chess.Board, played_uci: str, board_after: chess.Board) -> bool:
        values: dict[int, int] = {chess.PAWN: 100, chess.KNIGHT: 300, chess.BISHOP: 300, chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}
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
    def classify_game_iter(self, moves: list[str], depth: Optional[int] = None, on_move: Optional[Callable[[ClassificationResult], None]] = None) -> Iterator[ClassificationResult]:
        board: chess.Board = chess.Board()
        prev_swing: Optional[float] = None
        last_opening: Optional[str] = None
        last_eco: Optional[str] = None
        for i, uci in enumerate(moves):
            r: ClassificationResult = self.classify_move(board, uci, depth=depth, prev_win_prob_swing=prev_swing)
            r["ply"] = i
            r["turn"] = "white" if board.turn else "black"
            if r.get("opening") is not None:
                last_opening = r.get("opening")
                last_eco = r.get("eco")
            else:
                r["opening"] = last_opening
                r["eco"] = last_eco
            if r["classification"] in ("Mistake", "Blunder", "Inaccuracy"):
                prev_swing = float(r.get("win_prob_loss", 0))
            else:
                prev_swing = None
            if on_move is not None:
                on_move(r)
            yield r
            if r["classification"] == "Illegal":
                board = _board_after_illegal(board)
                continue
            try:
                board.push_uci(uci)
            except (ValueError, chess.IllegalMoveError):
                board = _board_after_illegal(board)
                continue

    def classify_game(self, moves: list[str], depth: Optional[int] = None, on_move: Optional[Callable[[ClassificationResult], None]] = None) -> list[ClassificationResult]:
        return list(self.classify_game_iter(moves, depth=depth, on_move=on_move))
    def quit(self) -> None:
        self.engine.quit()
    def __enter__(self) -> "Analyzer":
        return self
    def __exit__(self, *args: Any) -> None:
        self.quit()
