"""Game analysis with Stockfish. Separate from playing.

Playing: limit strength (Elo / Skill), 1 best move, fixed time per move.
Analysis: FULL strength always, MultiPV, depth-based, score + WDL + best line.
No Elo limit, ever.

Classification = Win-probability / Expected Points (EP) PRIMARY, cp-loss secondary.
  EP is in [0.0, 1.0] (1.0 = win, 0.5 = draw/equal, 0.0 = loss).
  ep_lost = ep_best - ep_played.

  Bands (when no special override triggers):
    Best       : cp_loss <= 10 AND ep_lost <= 0.02
    Excellent  : ep_lost <= 0.05
    Good       : ep_lost <= 0.10
    Inaccuracy : ep_lost <= 0.20
    Mistake    : ep_lost <= 0.35
    Blunder    : ep_lost > 0.35

  Specials (checked in order):
    1. Book      - resulting position is in opening TSV
    2. Illegal   - move is illegal in current position
    3. Forced    - only 1 legal move available
    4. Checkmate / Mate rules - handles checkmate, forced mate distance, missed mates
    5. Brilliant - Best/near-best move + genuine material sacrifice + still sound
    6. Great     - Best/near-best move + only good move (2nd best loses >= 0.15 EP)
    7. Miss      - opponent just swung the game, best wins decisively, you let it slip
"""
from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

import chess
import chess.engine

CLASSIFICATION_STYLE = {
    "Brilliant":  ("#26c2a3", "!!"),  # unchanged - matches screenshot
    "Great":      ("#749bbf", "!"),   # unchanged
    "Best":       ("#81b64c", "★"),   # was "" -> star, screenshot
    "Excellent":  ("#81b64c", "👍"),  # was "" -> thumbs-up, screenshot
    "Good":       ("#95b776", "✓"),   # was "" -> check, screenshot
    "Book":       ("#d5a47d", "📖"),  # was "" -> open book, screenshot
    "Inaccuracy": ("#f7c631", "?!"),  # unchanged
    "Mistake":    ("#ffa459", "?"),   # unchanged
    "Miss":       ("#ff7769", "✕"),   # was "?" -> cross, screenshot
    "Blunder":    ("#fa412d", "??"),  # unchanged
    "Forced":     ("#81b64c", "→"),   # was "" -> right arrow, screenshot
    "Illegal":    ("#fa412d", ""),   # not in screenshot, kept empty
}

COLORS = {k: v[0] for k, v in CLASSIFICATION_STYLE.items()}
RESET = "\033[0m"


class Classification(str):
    def __new__(cls, value: str) -> "Classification":
        return super().__new__(cls, value)

    def __str__(self) -> str:
        name = super().__str__()
        hexv, _ = CLASSIFICATION_STYLE.get(name, ("#ffffff", ""))
        r, g, b = int(hexv[1:3], 16), int(hexv[3:5], 16), int(hexv[5:7], 16)
        return f"\033[38;2;{r};{g};{b}m{name}{RESET}"

    @property
    def symbol(self) -> str:
        return CLASSIFICATION_STYLE.get(super().__str__(), ("#ffffff", ""))[1]


ClassificationResult = dict[str, Any]
AnalysisResult = dict[str, Any]
OpeningInfo = tuple[str, str]  # (eco, name)

PIECE_VALUES: dict[chess.PieceType, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}
MATE_SCORE_BASE = 100_000
MATE_STEP = 100
EP_DIVISOR = 400.0


def _material(board: chess.Board, color: chess.Color) -> int:
    return sum(
        PIECE_VALUES[p.piece_type]
        for p in board.piece_map().values()
        if p.color == color
    )


def _score_to_cp_for_color(score: Optional[chess.engine.PovScore], color: chess.Color) -> int:
    if score is None:
        return 0
    s = score.pov(color)
    if s.is_mate():
        m = s.mate()
        if m is None or m == 0:
            return 0
        dist = min(abs(m), 500)
        return (MATE_SCORE_BASE - dist * MATE_STEP) if m > 0 else (-MATE_SCORE_BASE + dist * MATE_STEP)
    return s.score() or 0


def _mate_dist(cp: int) -> Optional[int]:
    if abs(cp) > MATE_SCORE_BASE - 10_000:
        return (MATE_SCORE_BASE - abs(cp)) // MATE_STEP
    return None


def _cp_to_ep(cp: int) -> float:
    """Convert centipawns to Expected Points in [0.0, 1.0]."""
    if cp >= MATE_SCORE_BASE - 10_000:
        return 1.0
    if cp <= -MATE_SCORE_BASE + 10_000:
        return 0.0
    return 1.0 / (1.0 + math.exp(-cp / EP_DIVISOR))


def _is_sacrifice(board: chess.Board, move: chess.Move) -> bool:
    """Detect a genuine piece/exchange sacrifice on `move`."""
    piece = board.piece_at(move.from_square)
    if piece is None or piece.piece_type not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        return False

    mover = board.turn
    opponent = not mover
    moved_val = PIECE_VALUES[piece.piece_type]
    captured_piece = board.piece_at(move.to_square)
    captured_val = PIECE_VALUES[captured_piece.piece_type] if captured_piece and board.is_capture(move) else 0

    after = board.copy()
    after.push(move)

    dest = move.to_square
    opp_attackers = [
        after.piece_at(sq)
        for sq in after.attackers(opponent, dest)
        if after.piece_at(sq) and after.piece_at(sq).piece_type != chess.KING
    ]
    if not opp_attackers:
        return False

    cheapest_opp_val = min(PIECE_VALUES[p.piece_type] for p in opp_attackers if p is not None)
    net_if_taken = captured_val - moved_val
    if net_if_taken >= 0:
        return False

    my_defenders = [
        after.piece_at(sq)
        for sq in after.attackers(mover, dest)
        if after.piece_at(sq) and after.piece_at(sq).piece_type != chess.KING
    ]
    if not my_defenders and cheapest_opp_val <= moved_val:
        return True
    if my_defenders and cheapest_opp_val < moved_val:
        return True

    return False


def _board_after_illegal(board: chess.Board) -> chess.Board:
    parts = board.fen().split()
    was_black = parts[1] == "b"
    parts[1] = "w" if was_black else "b"
    parts[3] = "-"
    parts[4] = str(int(parts[4]) + 1)
    if was_black:
        parts[5] = str(int(parts[5]) + 1)
    return chess.Board(" ".join(parts))


def _starting_board(start_fen: Optional[str] = None) -> chess.Board:
    return chess.Board() if start_fen is None else chess.Board(start_fen)


def _fen_key(fen: str) -> str:
    return " ".join(fen.split()[:4])


class OpeningBook:
    def __init__(self, path: Optional[str] = None):
        if path is None:
            path = str(Path(__file__).resolve().parent.parent / "database" / "openings_fen.tsv")
        self.by_key: dict[str, OpeningInfo] = {}
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) < 3:
                        continue
                    eco, name, fen = parts[0], parts[1], parts[2]
                    self.by_key[_fen_key(fen)] = (eco, name)
        except FileNotFoundError:
            pass

    def lookup(self, board: chess.Board) -> Optional[OpeningInfo]:
        return self.by_key.get(_fen_key(board.fen()))

    def is_book_move(self, board: chess.Board, move: chess.Move) -> tuple[bool, Optional[OpeningInfo]]:
        after = board.copy()
        after.push(move)
        info = self.by_key.get(_fen_key(after.fen()))
        return (info is not None, info)


class Analyzer:
    def __init__(
        self,
        depth: int = 18,
        multipv: int = 3,
        threads: Optional[int] = None,
        hash_mb: Optional[int] = None,
        download_thread: Any = None,
        stockfish_path: Optional[str] = None,
    ):
        if stockfish_path is None:
            if download_thread is not None:
                download_thread.join()
                stockfish_path = str(Path(__file__).resolve().parent.parent / "applications" / "stockfish.exe")
            else:
                from src.download import ensure_stockfish
                stockfish_path = str(ensure_stockfish())

        self.engine = chess.engine.SimpleEngine.popen_uci(stockfish_path)
        self._options = self.engine.options
        self.name = self.engine.id.get("name", "Stockfish")

        config: dict[str, Any] = {"UCI_LimitStrength": False}
        if "Skill Level" in self._options:
            config["Skill Level"] = self._options["Skill Level"].max
        if "UCI_ShowWDL" in self._options:
            config["UCI_ShowWDL"] = True
        if threads is not None and "Threads" in self._options:
            config["Threads"] = self._clamp(threads, self._options["Threads"])
        elif "Threads" in self._options:
            default = self._options["Threads"].default or 1
            config["Threads"] = min(default, os.cpu_count() or default)
        if hash_mb is not None and "Hash" in self._options:
            config["Hash"] = self._clamp(hash_mb, self._options["Hash"])
        elif "Hash" in self._options:
            config["Hash"] = 1024 if depth >= 18 else self._options["Hash"].default

        self.engine.configure(config)
        self.depth = depth
        self.multipv = multipv
        self.book = OpeningBook()
        self._cache: dict[tuple[str, int, int], AnalysisResult] = {}

    @staticmethod
    def recommended_threads() -> int:
        return os.cpu_count() or 1

    @staticmethod
    def _clamp(value: int, opt: Any) -> int:
        if opt is None:
            return value
        if opt.min is not None:
            value = max(opt.min, value)
        if opt.max is not None:
            value = min(opt.max, value)
        return int(value)

    def analyze(
        self,
        board: chess.Board,
        depth: Optional[int] = None,
        multipv: Optional[int] = None,
        time: Optional[float] = None,
    ) -> AnalysisResult:
        eff_depth = self.depth if depth is None else depth
        eff_multipv = self.multipv if multipv is None else multipv
        key = (board.fen(), eff_depth, eff_multipv)
        if key in self._cache:
            return self._cache[key]

        limit = chess.engine.Limit(time=time) if time is not None else chess.engine.Limit(depth=eff_depth)
        info = self.engine.analyse(board, limit, multipv=eff_multipv)
        infos = info if isinstance(info, list) else [info]

        lines = []
        for entry in infos:
            if "pv" not in entry or not entry["pv"]:
                continue
            score = entry.get("score")
            lines.append({
                "best_move": entry["pv"][0].uci(),
                "pv": [m.uci() for m in entry["pv"]],
                "score": score,
                "score_cp": _score_to_cp_for_color(score, board.turn),
                "wdl": entry.get("wdl"),
            })

        result: AnalysisResult = {
            "fen": board.fen(),
            "turn": "white" if board.turn else "black",
            "best_move": lines[0]["best_move"] if lines else None,
            "lines": lines,
            "score": lines[0]["score"] if lines else None,
            "score_cp": lines[0]["score_cp"] if lines else None,
        }
        self._cache[key] = result
        return result

    def evaluate(self, board: chess.Board, depth: Optional[int] = None) -> Optional[int]:
        return self.analyze(board, depth=depth, multipv=1)["score_cp"]

    def analyze_game(
        self,
        moves: list[str],
        depth: Optional[int] = None,
        start_fen: Optional[str] = None,
    ) -> list[AnalysisResult]:
        board = _starting_board(start_fen)
        results = [self.analyze(board, depth=depth)]
        for uci in moves:
            try:
                board.push_uci(uci)
            except (ValueError, chess.IllegalMoveError):
                board = _board_after_illegal(board)
                continue
            results.append(self.analyze(board, depth=depth))
        return results

    def classify_move(
        self,
        board: chess.Board,
        played_uci: str,
        depth: Optional[int] = None,
        is_book: Optional[bool] = None,
        prev_win_prob_swing: Optional[float] = None,
    ) -> ClassificationResult:
        eff_depth = self.depth if depth is None else depth
        mover = board.turn

        before_opening = self.book.lookup(board)
        fallback_opening = before_opening[1] if before_opening else None
        fallback_eco = before_opening[0] if before_opening else None

        try:
            played_move = board.parse_uci(played_uci)
        except Exception:
            played_move = None

        if played_move is None or played_move not in board.legal_moves:
            return {
                "move": played_uci,
                "classification": Classification("Illegal"),
                "cp_loss": 0,
                "win_prob_loss": 0.0,
                "expected_points_lost": 0.0,
                "opening": fallback_opening,
                "eco": fallback_eco,
                "reason": "Move is illegal in the current position.",
            }

        # 1. Book move check
        after_opening: Optional[OpeningInfo] = None
        if is_book is None:
            book_hit, after_opening = self.book.is_book_move(board, played_move)
        else:
            book_hit = is_book
            if book_hit:
                tmp = board.copy()
                tmp.push(played_move)
                after_opening = self.book.lookup(tmp)

        if book_hit:
            op_info = after_opening or before_opening
            return {
                "move": played_uci,
                "classification": Classification("Book"),
                "cp_loss": 0,
                "win_prob_loss": 0.0,
                "expected_points_lost": 0.0,
                "opening": op_info[1] if op_info else None,
                "eco": op_info[0] if op_info else None,
                "reason": "Known opening theory move.",
            }

        # 2. Forced move check
        legal_moves = list(board.legal_moves)
        if len(legal_moves) == 1:
            return {
                "move": played_uci,
                "classification": Classification("Forced"),
                "cp_loss": 0,
                "win_prob_loss": 0.0,
                "expected_points_lost": 0.0,
                "opening": fallback_opening,
                "eco": fallback_eco,
                "reason": "Only legal move available.",
            }

        # 3. Engine search (MultiPV=3)
        info = self.engine.analyse(board, chess.engine.Limit(depth=eff_depth), multipv=3)
        infos = info if isinstance(info, list) else [info]
        if not infos or not infos[0].get("pv"):
            return {
                "move": played_uci,
                "classification": Classification("Good"),
                "cp_loss": 0,
                "win_prob_loss": 0.0,
                "expected_points_lost": 0.0,
                "opening": fallback_opening,
                "eco": fallback_eco,
                "reason": "No engine principal variation available.",
            }

        best_move = infos[0]["pv"][0]
        best_uci = best_move.uci()
        best_cp = _score_to_cp_for_color(infos[0].get("score"), mover)

        second_cp: Optional[int] = None
        if len(infos) > 1 and infos[1].get("pv"):
            second_cp = _score_to_cp_for_color(infos[1].get("score"), mover)

        played_cp: Optional[int] = None
        for entry in infos:
            if entry.get("pv") and entry["pv"][0] == played_move:
                played_cp = _score_to_cp_for_color(entry.get("score"), mover)
                break

        after_board = board.copy()
        after_board.push(played_move)

        if played_cp is None:
            pi = self.engine.analyse(after_board, chess.engine.Limit(depth=eff_depth), multipv=1)
            pis = pi if isinstance(pi, list) else [pi]
            played_cp = _score_to_cp_for_color(pis[0].get("score"), mover) if pis else best_cp

        cp_loss = max(0, best_cp - played_cp)
        ep_best = _cp_to_ep(best_cp)
        ep_played = _cp_to_ep(played_cp)
        ep_lost = max(0.0, ep_best - ep_played)

        base: ClassificationResult = {
            "move": played_uci,
            "cp_loss": cp_loss,
            "win_prob_loss": ep_lost,
            "expected_points_lost": ep_lost,
            "best_move": best_uci,
            "opening": fallback_opening,
            "eco": fallback_eco,
        }

        if after_board.is_checkmate():
            return {
                **base,
                "classification": Classification("Best"),
                "reason": "Checkmate.",
            }

        # 4. Mate distance handling
        mb = _mate_dist(best_cp)
        mp = _mate_dist(played_cp)
        if mb is not None or mp is not None:
            if mb is not None and mp is not None and (best_cp > 0) == (played_cp > 0):
                if best_cp > 0:
                    diff = mp - mb
                    if diff <= 0:
                        cls, reason = "Best", f"Fastest forced mate (in {mp})."
                    elif diff == 1:
                        cls, reason = "Excellent", f"Forced mate in {mp} (best was mate in {mb})."
                    elif diff == 2:
                        cls, reason = "Mistake", f"Slowed mate from {mb} to {mp} moves."
                    else:
                        cls, reason = "Blunder", f"Severely delayed mate from {mb} to {mp} moves."
                else:
                    diff = mb - mp
                    if diff <= 0:
                        cls, reason = "Best", "Longest resistance against forced mate."
                    elif diff <= 2:
                        cls, reason = "Inaccuracy", "Slightly shortened opponent's mate."
                    else:
                        cls, reason = "Blunder", "Allowed a much faster forced mate."
                return {**base, "classification": Classification(cls), "reason": reason}

            if mb is not None and mp is None and best_cp > 0:
                if ep_played > 0.65:
                    return {
                        **base,
                        "classification": Classification("Miss"),
                        "reason": "Missed a forced mate, though a strong advantage remains.",
                    }
                return {
                    **base,
                    "classification": Classification("Blunder"),
                    "reason": "Missed a forced mate and threw away the win.",
                }

            if mp is not None and mb is None and played_cp < 0:
                return {
                    **base,
                    "classification": Classification("Blunder"),
                    "reason": f"Walked into a forced mate in {mp}.",
                }

        # 5. Brilliant: Best/near-best + genuine sacrifice + still sound
        if _is_sacrifice(board, played_move) and cp_loss <= 10 and ep_lost <= 0.02 and ep_played > 0.55:
            return {
                **base,
                "classification": Classification("Brilliant"),
                "reason": f"Sound piece sacrifice while keeping advantage ({ep_played:.0%} win expectancy).",
            }

        # 6. Great: Best/near-best + only good move (2nd choice loses >= 0.15 EP)
        if (
            cp_loss <= 10
            and ep_lost <= 0.02
            and second_cp is not None
            and mb is None
            and ep_best < 0.95
        ):
            ep_second = _cp_to_ep(second_cp)
            if ep_best - ep_second >= 0.15:
                return {
                    **base,
                    "classification": Classification("Great"),
                    "reason": "Only move that keeps a strong evaluation.",
                }

        # 7. Miss: Opponent just swung the game, you had a decisive win, and let it slip
        if prev_win_prob_swing is not None and ep_best > 0.90 and ep_played < 0.65 and ep_lost > 0.20:
            return {
                **base,
                "classification": Classification("Miss"),
                "reason": "Missed a clear winning opportunity after opponent's error.",
            }

        # 8. Standard EP bands
        if cp_loss <= 10 and ep_lost <= 0.02:
            cls, reason = "Best", "Matches or nearly matches the engine's top choice."
        elif ep_lost <= 0.05:
            cls, reason = "Excellent", f"Minimal win-probability loss ({ep_lost:.1%})."
        elif ep_lost <= 0.10:
            cls, reason = "Good", f"Small win-probability loss ({ep_lost:.1%})."
        elif ep_lost <= 0.20:
            cls, reason = "Inaccuracy", f"Lost {ep_lost:.1%} expected points; {best_uci} was stronger."
        elif ep_lost <= 0.35:
            cls, reason = "Mistake", f"Significant drop of {ep_lost:.1%} expected points; {best_uci} was much better."
        else:
            cls, reason = "Blunder", f"Major drop of {ep_lost:.1%} expected points; {best_uci} was available."

        return {**base, "classification": Classification(cls), "reason": reason}

    def classify_game_iter(
        self,
        moves: list[str],
        depth: Optional[int] = None,
        on_move: Optional[Callable[[ClassificationResult], None]] = None,
        start_fen: Optional[str] = None,
    ) -> Iterator[ClassificationResult]:
        board = _starting_board(start_fen)
        start_ply = board.ply()
        prev_swing: Optional[float] = None
        last_opening: Optional[str] = None
        last_eco: Optional[str] = None

        for i, uci in enumerate(moves):
            r = self.classify_move(board, uci, depth=depth, prev_win_prob_swing=prev_swing)
            r["ply"] = i + start_ply
            r["turn"] = "white" if board.turn else "black"

            if r.get("opening") is not None:
                last_opening = r.get("opening")
                last_eco = r.get("eco")
            else:
                r["opening"] = last_opening
                r["eco"] = last_eco

            if r["classification"] in ("Mistake", "Blunder", "Inaccuracy"):
                prev_swing = float(r.get("expected_points_lost", 0.0))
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

    def classify_game(
        self,
        moves: list[str],
        depth: Optional[int] = None,
        on_move: Optional[Callable[[ClassificationResult], None]] = None,
        start_fen: Optional[str] = None,
    ) -> list[ClassificationResult]:
        return list(self.classify_game_iter(moves, depth=depth, on_move=on_move, start_fen=start_fen))

    def quit(self) -> None:
        self.engine.quit()

    def __enter__(self) -> "Analyzer":
        return self

    def __exit__(self, *args: Any) -> None:
        self.quit()