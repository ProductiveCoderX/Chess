import chess.engine
import os

class Engine:
    def __init__(self, engine_name='stockfish', time=1, elo=1500):
        project_root = os.path.dirname(__file__)
        stockfish_path = os.path.join(project_root, 'engines', 'stockfish.exe')
        if engine_name.lower() == 'stockfish':
            engine_name = stockfish_path
        self.engine = chess.engine.SimpleEngine.popen_uci(engine_name)
        self.time = time
        self.engine.configure({
            "UCI_LimitStrength": True,
            "UCI_Elo": min(max(elo, 1320), 3190)
        })

    def get_best_move(self, board):
        move = self.engine.play(board, chess.engine.Limit(time=self.time)).move
        if move:
            return move.uci()

    def quit(self):
        self.engine.quit()
