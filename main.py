from src.board import board
from src.pgn import PGN
from src.setting import Setting
from src.visual import Visual
from src.engine import Engine
from src.download import ensure_stockfish_async
from src.sound import sound
from typing import Literal, Optional
import pygame
import chess
import sys
import time

Game_modes = Literal['Player vs Player', 'Player vs Computer', 'Computer vs Computer']

class main:

    def __init__(self, fen=None, Game_mode:Game_modes='Player vs Computer', color='White', elo=3190, engine_time=1):
        self._board = board(chess.Board(fen if fen else chess.STARTING_FEN))
        self._visual = Visual(chess.Board(fen if fen else chess.STARTING_FEN), board_theme='wood', piece_theme='neo')
        self._sound = sound()
        self._pgn = PGN()
        # Only download / start Stockfish when a computer is actually playing.
        # Start download in background FIRST, so board/sound setup runs in parallel.
        self._needs_engine = 'computer' in Game_mode.lower()
        self._download_thread = ensure_stockfish_async() if self._needs_engine else None
        self._engine = Engine('stockfish', time=engine_time, elo=elo, download_thread=self._download_thread) if self._needs_engine else None
        self._setting = Setting()
        self._from = None
        self._to = None
        self._action = None
        self._legality = None
        self._color = None
        self._king_position = None
        self._action_list = []
        self._undone_moves = []
        self._result = None
        self._reason = None
        self._game_mode = Game_mode
        self._promote_to = 'Queen'
        self._player_color = self._board.white if color.lower() == 'white' else self._board.black
        self._opponent_color = not self._player_color

    def _initialize_board(self):
        # display_screen() already loads board + pieces and redraws once.
        self._visual.display_screen()
    
    def _rotate_board(self):
        self._visual.toggle_orientation()

    def _split_move(self, move: str):
        if move:
            From, To = move[:2], move[2:4]
            Promote_to = move[4] if len(move) == 5 else None
            if Promote_to:
                Promote_to = [piece for piece, symbol in self._board.promoting_piece.items() if symbol == Promote_to][0]
            return From, To, Promote_to
        else:
            return None, None, None

    def move_piece(self, from_square, to_square, promote_to: str=None):
        self._action, self._legality, self._color, self._king_position = self._board.move_piece(from_square, to_square)
        if self._legality == 'legal':
            self._undone_moves.clear()
            self._visual.move_piece(from_square, to_square)
            if self._action == 'enpassant':
                self._sound.play('capture')
            else:
                self._sound.play(self._action)
            self._action_list.append(self._action)
        
        elif self._board.is_promotion(from_square, to_square):
            if promote_to:
                promote_to = promote_to.capitalize()
                self._action, self._legality, self._color, self._king_position = self._board.move_piece(from_square, to_square, promote_to)
                if self._legality == 'legal':
                    self._visual.move_piece(from_square, to_square, promote_to)
                    self._sound.play(self._action)
                    self._action_list.append(self._action)

    def undo(self):
        move = self._board.undo()
        if move:
            self._visual.undo()
            self._from = self._to = None
            self._undone_moves.append(move)
            if self._action_list:
                self._action_list.pop()

            if self._action_list:
                self._action = self._action_list[-1]
                if self._action == 'enpassant':
                    self._sound.play('capture')
                else:
                    self._sound.play(self._action)
            else:
                self._action = self._legality = self._king_position = self._color = None

    def redo(self):
        if not self._undone_moves:
            return False

        move = self._undone_moves.pop()
        if self._board.redo(move):
            uci = move.uci()
            From, To, promote_to = self._split_move(uci)
            self._visual.move_piece(From, To, promote_to)
            self._action_list.append(self._action_list[-1] if self._action_list else 'move')
            self._from = self._to = None
            return True
        return False

    def turn(self):
        if self._game_mode == 'Player vs Player':
            return self._player_color
        elif self._game_mode == 'Player vs Computer':
            return self._board.Board.turn

    def is_game_over(self):
        self._result, self._reason = self._board.is_game_over()
        return bool(self._result)

    def engine_move(self):
        if self._engine is None:
            return None
        return self._engine.get_best_move(self._board.Board)

    def mainloop(self):
        game = True

        # Display the chess board
        self._initialize_board()

        if self._player_color == self._board.black and 'computer' in self._game_mode.lower():
            print('Rotating board for black player...')
            self._rotate_board()

        while True:

            if self._game_mode == 'Computer vs Computer' and game:
                From, To, promote_to = self._split_move(self.engine_move())
                if From:
                    self.move_piece(From, To, promote_to)

            for event in pygame.event.get():
                # Resize: Pygame clears the window on resize - redraw immediately.
                # Without this, screen stays black until next move/undo (which redraws).
                if event.type == pygame.VIDEORESIZE:
                    self._visual.resize(event.w, event.h)
                    continue
                if event.type == pygame.VIDEOEXPOSE:
                    self._visual.redraw()
                    continue
                # Selecting game modes.               
                if event.type == pygame.MOUSEBUTTONDOWN and self.is_game_over() == False:
                    if self.turn() == self._player_color:
                        pos = pygame.mouse.get_pos()
                        square, piece_color = self._visual.get_square_info_and_piece_color(pos)
                        if square is None:
                            continue  # clicked in black bars outside board

                        # Getting initial and final position of piece for making move
                        if self._from == None:
                            self._from = square if piece_color == self._board.piece_color() else None
                        elif self._to == None:
                            self._to,self._from = (square,self._from) if piece_color != self._board.piece_color() else (None,square)
                        print(self._from,self._to)
                        # Making move of the piece
                        if self._from != None and self._to != None:
                            self.move_piece(self._from,self._to, self._promote_to)

                            self._from = self._to = None
                    if self.turn() == self._opponent_color:
                        From, To, promote_to = self._split_move(self.engine_move())
                        if From:
                            self.move_piece(From, To, promote_to)

                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_LEFT:
                        game = True
                        self.undo()
                    
                    elif event.key == pygame.K_RIGHT:
                        self.redo()

                    elif event.key == pygame.K_UP:
                        pass

                    elif event.key == pygame.K_DOWN:
                        pass

                    elif event.key == pygame.K_SPACE:
                        game = not game

                elif event.type == pygame.QUIT:
                    pygame.quit()
                    sys.exit()

            # Checking whether the game is ended or not
            if self.is_game_over() and game:
                game = False
                self._sound.play('end')
                print(self._result,'by',self._reason)

            pygame.display.update()

main = main()
main.mainloop()
