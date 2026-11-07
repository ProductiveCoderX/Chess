from src.board import board
from src.pgn import PGN
from src.setting import Setting
from src.visual import Visual
from src.engine import Engine
from src.sound import sound
from typing import Literal, Optional
import pygame
import chess
import sys
import time

Game_modes = Literal['Player vs Player', 'Player vs Computer', 'Computer vs Computer']

class main:

    def __init__(self, fen=None, Game_mode:Game_modes='Player vs Computer', color='White', elo=3190, engine_time=1):
        self.board = board(chess.Board(fen if fen else chess.STARTING_FEN))
        self.visual = Visual(chess.Board(fen if fen else chess.STARTING_FEN))
        self.sound = sound()
        self.pgn = PGN()
        self.engine = Engine('engines/stockfish', time=engine_time, elo=elo)
        self.setting = Setting()
        self.From = None
        self.To = None
        self.action = None
        self.legality = None
        self.color = None
        self.king_position = None
        self.action_list = []
        self.undone_moves = []
        self.result = None
        self.reason = None
        self.game_mode = Game_mode
        self.promote_to = 'Queen'
        self.player_color = self.board.white if color.lower() == 'white' else self.board.black
        self.opponent_color = not self.player_color

    def initialize_board(self):
        self.visual.display_screen()
        self.visual.draw_board()
        self.visual.load_piece_images()
        self.visual.draw_pieces()
    
    def rotate_board(self):
        self.visual.toggle_orientation()

    def split_move(self, move: str):
        if move:
            From, To = move[:2], move[2:4]
            Promote_to = move[4] if len(move) == 5 else None
            if Promote_to:
                Promote_to = [piece for piece, symbol in self.board.promoting_piece.items() if symbol == Promote_to][0]
            return From, To, Promote_to
        else:
            return None, None, None

    def move_piece(self, From, To,promote_to: str=None):
        self.action, self.legality, self.color, self.king_position = self.board.move_piece(From, To)
        if self.legality == 'legal':
            self.undone_moves.clear()
            self.visual.move_piece(From, To)
            if self.action == 'enpassant':
                self.sound.play('capture')
            else:
                self.sound.play(self.action)
            self.action_list.append(self.action)
        
        elif self.board.is_promotion(From, To):
            if promote_to:
                promote_to = promote_to.capitalize()
                self.action, self.legality, self.color, self.king_position = self.board.move_piece(From, To, promote_to)
                if self.legality == 'legal':
                    self.visual.move_piece(From, To, promote_to)
                    self.sound.play(self.action)
                    self.action_list.append(self.action)

    def undo(self):
        move = self.board.undo()
        if move:
            self.visual.undo()
            self.From = self.To = None
            self.undone_moves.append(move)
            if self.action_list:
                self.action_list.pop()

            if self.action_list:
                self.action = self.action_list[-1]
                if self.action == 'enpassant':
                    self.sound.play('capture')
                else:
                    self.sound.play(self.action)
            else:
                self.action = self.legality = self.king_position = self.color = None

    def redo(self):
        if not self.undone_moves:
            return False

        move = self.undone_moves.pop()
        if self.board.redo(move):
            uci = move.uci()
            From, To, promote_to = self.split_move(uci)
            self.visual.move_piece(From, To, promote_to)
            self.action_list.append(self.action_list[-1] if self.action_list else 'move')
            self.From = self.To = None
            return True
        return False

    def turn(self):
        if self.game_mode == 'Player vs Player':
            return self.player_color
        elif self.game_mode == 'Player vs Computer':
            return self.board.Board.turn

    def is_game_over(self):
        self.result, self.reason = self.board.is_game_over()
        return bool(self.result)

    def engine_move(self):
        return self.engine.get_best_move(self.board.Board)

    def mainloop(self):
        game = True

        # Display the chess board
        self.initialize_board()

        if self.player_color == self.board.black and 'computer' in self.game_mode.lower():
            print('Rotating board for black player...')
            self.rotate_board()

        while True:

            if self.game_mode == 'Computer vs Computer' and game:
                From, To, promote_to = self.split_move(self.engine_move())
                if From:
                    self.move_piece(From, To, promote_to)

            for event in pygame.event.get():
                # Selecting game modes.               
                if event.type == pygame.MOUSEBUTTONDOWN and self.is_game_over() == False:
                    if self.turn() == self.player_color:
                        pos = pygame.mouse.get_pos()
                        square, piece_color = self.visual.get_square_info_and_piece_color(pos)

                        # Getting initial and final position of piece for making move
                        if self.From == None:
                            self.From = square if piece_color == self.board.piece_color() else None
                        elif self.To == None:
                            self.To,self.From = (square,self.From) if piece_color != self.board.piece_color() else (None,square)
                        print(self.From,self.To)
                        # Making move of the piece
                        if self.From != None and self.To != None:
                            self.move_piece(self.From,self.To, self.promote_to)

                            self.From = self.To = None
                    if self.turn() == self.opponent_color:
                        From, To, promote_to = self.split_move(self.engine_move())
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
                self.sound.play('end')
                print(self.result,'by',self.reason)

            pygame.display.update()

main = main()
main.mainloop()
