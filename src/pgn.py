import chess.pgn

class PGN:
    def __init__(self):
        pass

    def load_game(self,game):
        '''Write the game file address'''
        with open(game) as file:
            self.pgn=chess.pgn.read_game(file)
        return [moves for moves in self.pgn.mainline_moves()]
