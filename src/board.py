import chess

class board:

    def __init__(self, board: chess.Board):
        self.Board = board
        self.white = chess.WHITE
        self.black = chess.BLACK
        self.white_pieces = {'Pawn':'P', 'King':'K', 'Queen':'Q', 'Rook':'R', 'Bishop':'B', 'Knight':'N'}
        self.black_pieces = {'Pawn':'p', 'King':'k', 'Queen':'q', 'Rook':'r', 'Bishop':'b', 'Knight':'n'}
        self.promoting_piece = {'Queen':'q', 'Rook':'r', 'Bishop':'b', 'Knight':'n'}

    def piece_color(self):
        'Returns Color of piece'
        if self.Board.turn == self.white:
            return 'white'
        else:
            return 'black'

    def is_promotion(self, From, To):
        """
        Checks if the move involves a pawn promotion.
        Args:
            From (str): Starting square (e.g., 'e7').
            To (str): Destination square (e.g., 'e8').
        Returns:
            bool: True if the move is a pawn promotion, False otherwise.
        """
        # Get the piece at the starting square
        piece = self.Board.piece_at(chess.parse_square(From))

        # Check if the piece is a pawn
        if piece and piece.piece_type == chess.PAWN:
            # Check if the destination is the promotion rank
            if self.Board.turn == self.white and To[1] == "8":
                return True  # White pawn promotion
            elif self.Board.turn == self.black and To[1] == "1":
                return True  # Black pawn promotion
        
        return False
    
    def move_piece(self, From, To, promotion_piece: str=None):

        # Before making move
        move = From + To
        Move = chess.Move.from_uci(move)

        if self.Board.is_castling(Move):
            action = 'castle'

        elif self.Board.is_en_passant(Move):
            action = 'enpassant'

        elif self.is_promotion(From, To):
            if promotion_piece:
                promotion_piece = promotion_piece.capitalize()
                if promotion_piece in self.promoting_piece:
                    move += self.promoting_piece[promotion_piece]
                    Move = chess.Move.from_uci(move)

            if self.Board.is_capture(Move):
                action = 'capture'
            else:
                action = 'promotion'

        elif self.Board.is_capture(Move):
            action = 'capture'

        else:
            action = 'move'

        king_position = self.Board.king(self.Board.turn)
        color = self.piece_color()

        if self.Board.is_legal(Move):
            self.Board.push(Move)
            legality='legal'
        else:
            legality = 'illegal'

        # After making move
        if self.Board.is_check():
            action = 'check'
            color = self.piece_color()
            king_position = self.Board.king(self.Board.turn)

        return (action,legality,color,king_position)

    def undo(self):
        '''Undo the last move'''
        if self.Board.move_stack:
            return self.Board.pop()

    def redo(self, move):
        '''Redo a previously undone legal move.'''
        move = move if isinstance(move, chess.Move) else chess.Move.from_uci(move)
        if move in self.Board.legal_moves:
            self.Board.push(move)
            return move

    def legal_moves(self):
        moves = [str(move) for move in self.Board.legal_moves]
        return moves

    def is_game_over(self):
        result = reason = None

        if self.Board.is_checkmate():
            result = f"{'white' if self.Board.turn == self.black else 'black'} won"
            reason = 'Checkmate'
        else:
            if self.Board.is_fifty_moves():
                result, reason = 'Draw', 'Fifty moves'
            elif self.Board.is_stalemate():
                result ,reason = 'Draw', 'Stalemate'
            elif self.Board.is_repetition():
                result, reason = 'Draw', 'Repetition'
            elif self.Board.is_insufficient_material():
                result, reason = 'Draw', 'Insufficient Material'

        return (result, reason)

    def restart(self):
        self.Board.reset()

    def move_history(self):
        '''To get move history in uci form.'''
        return [chess.Move.uci(i) for i in self.Board.move_stack]
