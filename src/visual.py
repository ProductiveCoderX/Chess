import pygame
import chess
import os

class Visual:
    # Defaults: green board + classic pieces (user's choice).
    # Boards: assets/images/boards/<theme>.png (1600x1600)
    # Pieces: assets/images/pieces/<theme>/<file>.png, files named wk.png, bq.png, ...
    #   1st letter = colour: w = white, b = black
    #   2nd letter = piece:  k, q, r, b, n, p
    def __init__(self, chess_board, board_theme="green", piece_theme="classic"):
        self.board = chess_board  # Accept a chess.Board object
        self.screenheight = 800
        self.screenwidth = 800
        self.rows = self.cols = 8
        self.square_size = self.screenheight // self.rows  # Size of a square
        self.screen = None
        self.board_theme = board_theme
        self.piece_theme = piece_theme
        _base = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "images")
        self.boards_path = os.path.join(_base, "boards")
        self.pieces_path = os.path.join(_base, "pieces")
        self.image_path = os.path.join(self.pieces_path, self.piece_theme)
        self.board_image = None  # Scaled board PNG, loaded by load_board_image()
        self.piece_images = {}  # Dictionary to store loaded piece images
        self.promoting_piece = {'Queen':'q', 'Rook':'r', 'Bishop':'b', 'Knight':'n'}
        self.dark_square_color = (119, 154, 88)
        self.light_square_color = (234, 235, 200)
        self.flipped = False  # Flag to indicate board orientation
        pygame.init()

    def display_screen(self):
        """Initialize the game window."""
        self.screen = pygame.display.set_mode([self.screenwidth, self.screenheight])
        pygame.display.set_caption('Chess')

    def load_board_image(self):
        """Load assets/images/boards/<theme>.png, scaled to the window once."""
        file_path = os.path.join(self.boards_path, f"{self.board_theme}.png")
        if os.path.exists(file_path):
            image = pygame.image.load(file_path).convert()
            self.board_image = pygame.transform.smoothscale(
                image, (self.screenwidth, self.screenheight)
            )
        else:
            self.board_image = None  # Fallback: draw coloured squares

    def set_board_theme(self, theme):
        """Switch board theme, e.g. visual.set_board_theme("blue")."""
        self.board_theme = theme
        self.load_board_image()
        self.draw_board()
        self.draw_pieces()

    def set_piece_theme(self, theme):
        """Switch piece theme, e.g. visual.set_piece_theme("neo")."""
        self.piece_theme = theme
        self.image_path = os.path.join(self.pieces_path, self.piece_theme)
        self.load_piece_images()
        self.draw_board()
        self.draw_pieces()

    def draw_board(self):
        """Draw the board PNG if loaded, else coloured squares."""
        if self.board_image is not None:
            self.screen.blit(self.board_image, (0, 0))
        else:
            for row in range(self.rows):
                for col in range(self.cols):
                    if (row + col) % 2 == 0:
                        color = self.light_square_color        # Light Squares
                    else:
                        color = self.dark_square_color         # Dark Squares
                    rect = (col * self.square_size, row * self.square_size, self.square_size, self.square_size)
                    pygame.draw.rect(self.screen, color, rect)

        pygame.display.flip()

    def load_piece_images(self):
        """Load pieces from assets/images/pieces/<theme>/, files named wk.png, bn.png, ..."""
        # chess symbol (P/N/B/R/Q/K, upper = white) -> file name (w/b + k/q/r/b/n/p)
        pieces = {
            'P': 'wp.png', 'N': 'wn.png', 'B': 'wb.png',
            'R': 'wr.png', 'Q': 'wq.png', 'K': 'wk.png',
            'p': 'bp.png', 'n': 'bn.png', 'b': 'bb.png',
            'r': 'br.png', 'q': 'bq.png', 'k': 'bk.png'
        }

        for piece, filename in pieces.items():
            file_path = os.path.join(self.image_path, filename)
            if os.path.exists(file_path):
                image = pygame.image.load(file_path).convert_alpha()
                self.piece_images[piece] = pygame.transform.smoothscale(
                    image, (self.square_size, self.square_size)
                )

    def draw_pieces(self):
        """Draw pieces on the board based on the chess.Board state."""
        for square, piece in self.board.piece_map().items():
            col = square % 8  # Column index (0-7)
            row = 7 - (square // 8)  # Row index (0-7, flipped vertically)
            if self.flipped:
                col = 7 - col
                row = 7 - row
            x = col * self.square_size
            y = row * self.square_size
            piece_symbol = piece.symbol()
            if piece_symbol in self.piece_images:
                square_rect = pygame.Rect(x, y, self.square_size, self.square_size)
                self.screen.blit(
                    self.piece_images[piece_symbol],
                    self.piece_images[piece_symbol].get_rect(center=square_rect.center)
                )

        pygame.display.flip()

    def toggle_orientation(self):
        """Toggle the board orientation."""
        self.flipped = not self.flipped
        self.draw_board()
        self.draw_pieces()

    def get_square_info_and_piece_color(self, pos):
        """Convert mouse position to board square."""
        x, y = pos
        col = x // self.square_size
        row = 7 - (y // self.square_size)  # Invert row to match chess.Board
        if self.flipped:
            col = 7 - col
            row = 7 - row
        square = chess.square(col, row)
        color = self.board.piece_at(square)
        if color != None:
            color = 'white' if color.symbol().isupper() else 'black'
        square_name = chess.square_name(square)
        return square_name, color

    def move_piece(self, From, To, promotion: str=None):
        """
        Move a piece on the board based on algebraic notation (e.g., 'e2e4').
        :param move_notation: String representation of the move (e.g., 'e2e4').
        """
        move_notation = From + To
        promotion = promotion.capitalize() if type(promotion) == str else None
        if promotion:
            promotion = promotion.capitalize()
            if promotion in self.promoting_piece:
                move_notation += self.promoting_piece[promotion]
        # Parse the move using the chess library
        move = chess.Move.from_uci(move_notation)

        # Check if the move is legal
        self.board.push(move)  # Make the move on the board
        self.draw_board()      # Redraw the board
        self.draw_pieces()     # Redraw the pieces

    def undo(self):
        """Undo the last move."""
        if self.board.move_stack:
            self.board.pop()
            self.draw_board()
            self.draw_pieces()

if __name__ == "__main__":
    board = chess.Board()
    visual = Visual(board, board_theme='wood', piece_theme='neo')  # green board + classic pieces by default
    visual.display_screen()
    visual.load_board_image()
    visual.draw_board()
    visual.load_piece_images()
    visual.draw_pieces()

    # Example move: e2 to e4
    import time
    time.sleep(2)  # Wait for 2 seconds to see the move
    visual.move_piece('e2', 'e4')
    time.sleep(2)  # Wait for 2 seconds to see the move