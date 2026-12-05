from src.download import ensure_stockfish

import chess.engine
import os
from pathlib import Path


class Engine:
    """Stockfish wrapper. All limits come from the engine itself.

    After popen_uci(), we read engine.options and use ONLY what it reports:
      - UCI_Elo min/max, Skill Level min/max, Threads min/max/default, Hash min/max/default
    If an engine does not report an option, we treat it as unsupported
    and never configure it. No Stockfish 18 / 19 numbers are assumed.
    """

    def __init__(self, engine_name='stockfish', time=1, elo=None,
                 skill_level=None, threads=None, hash_mb=None,
                 download_thread=None):
        if download_thread is not None:
            download_thread.join()
            stockfish_path = Path(__file__).resolve().parent.parent / "applications" / "stockfish.exe"
        else:
            stockfish_path = ensure_stockfish()

        if engine_name.lower() == 'stockfish':
            engine_name = str(stockfish_path)

        self.engine = chess.engine.SimpleEngine.popen_uci(engine_name)
        self.time = time

        # --- Dynamic limits: ONLY what this engine reports, or None ---
        self.name = self.engine.id.get("name", engine_name)
        self._options = self.engine.options

        self.elo_min, self.elo_max = self._option_range("UCI_Elo")
        self.skill_min, self.skill_max = self._option_range("Skill Level")
        self.threads_min, self.threads_max = self._option_range("Threads")
        self.hash_min, self.hash_max = self._option_range("Hash")
        self.threads_default = self._option_default("Threads")
        self.hash_default = self._option_default("Hash")

        # Dynamic defaults: the engine's own default, not our guess.
        # Threads: engine default, but never more than this PC has.
        if threads is None:
            threads = self.threads_default
            if threads is not None and self.threads_max is not None:
                threads = min(threads, os.cpu_count() or threads)
        if hash_mb is None:
            hash_mb = self.hash_default

        self.threads = self._clamp_or_none(threads, self.threads_min, self.threads_max)
        self.hash_mb = self._clamp_or_none(hash_mb, self.hash_min, self.hash_max)

        config = {}
        if self.threads is not None:
            config["Threads"] = self.threads
        if self.hash_mb is not None:
            config["Hash"] = self.hash_mb
        if config:
            self.engine.configure(config)

        self.elo = None
        self.skill_level = None
        if elo is not None:
            self.set_elo(elo)
        elif skill_level is not None:
            self.set_skill_level(skill_level)
        else:
            self.set_full_strength()

    # --- helpers: no fallback numbers, None = "engine didn't report it" ---
    def _option_range(self, name):
        opt = self._options.get(name)
        if opt is None:
            return None, None
        return opt.min, opt.max

    def _option_default(self, name):
        opt = self._options.get(name)
        return opt.default if opt is not None else None

    @staticmethod
    def _clamp_or_none(value, lo, hi):
        if value is None:
            return None
        if lo is not None:
            value = max(lo, value)
        if hi is not None:
            value = min(hi, value)
        return int(value)

    # --- strength, changeable mid-game without restarting ---
    def set_elo(self, elo):
        """Clamped to THIS engine's UCI_Elo range. elo >= max -> full strength.
        Returns None if this engine has no UCI_Elo option."""
        if self.elo_min is None or self.elo_max is None:
            return self.set_skill_level(self.skill_max)
        elo = self._clamp_or_none(elo, self.elo_min, self.elo_max)
        self.elo = elo
        self.skill_level = None
        if elo >= self.elo_max:
            self.engine.configure({"UCI_LimitStrength": False})
        else:
            self.engine.configure({
                "UCI_LimitStrength": True,
                "UCI_Elo": elo,
            })
        return elo

    def set_skill_level(self, level):
        """Clamped to THIS engine's Skill Level range.
        Returns None if this engine has no Skill Level option."""
        if self.skill_min is None or self.skill_max is None or level is None:
            return None
        level = self._clamp_or_none(level, self.skill_min, self.skill_max)
        self.skill_level = level
        self.elo = None
        self.engine.configure({
            "UCI_LimitStrength": False,
            "Skill Level": level,
        })
        return level

    def set_full_strength(self):
        self.elo = None
        self.skill_level = None
        cfg = {"UCI_LimitStrength": False}
        if self.skill_max is not None:
            cfg["Skill Level"] = self.skill_max
        self.engine.configure(cfg)

    def set_threads(self, threads):
        if self.threads_min is None or self.threads_max is None:
            return None
        self.threads = self._clamp_or_none(threads, self.threads_min, self.threads_max)
        self.engine.configure({"Threads": self.threads})
        return self.threads

    def set_hash(self, hash_mb):
        if self.hash_min is None or self.hash_max is None:
            return None
        self.hash_mb = self._clamp_or_none(hash_mb, self.hash_min, self.hash_max)
        self.engine.configure({"Hash": self.hash_mb})
        return self.hash_mb

    # --- play ---
    def get_best_move(self, board, time=None):
        move = self.engine.play(
            board, chess.engine.Limit(time=self.time if time is None else time)
        ).move
        if move:
            return move.uci()

    def quit(self):
        self.engine.quit()
