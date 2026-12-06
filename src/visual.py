import pygame
import chess
import os

class Visual:
    # Defaults: green board + classic pieces.
    # Boards: assets/images/boards/<theme>.png (1600x1600)
    # Pieces: assets/images/pieces/<theme>/<file>.png, files named wk.png, bq.png, ...
    #   1st letter = colour: w = white, b = black
    #   2nd letter = piece:  k, q, r, b, n, p
    def __init__(self, chess_board, board_theme="green", piece_theme="classic"):
        self.board = chess_board
        self.screenheight = 800
        self.screenwidth = 800
        self.rows = self.cols = 8
        self.square_size = self.screenheight // self.rows
        self.screen = None
        self.board_theme = board_theme
        self.piece_theme = piece_theme
        _base = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "images")
        self.boards_path = os.path.join(_base, "boards")
        self.pieces_path = os.path.join(_base, "pieces")
        self.image_path = os.path.join(self.pieces_path, self.piece_theme)
        self.board_image = None
        self.piece_images = {}
        self.promoting_piece = {'Queen': 'q', 'Rook': 'r', 'Bishop': 'b', 'Knight': 'n'}
        self.dark_square_color = (119, 154, 88)
        self.light_square_color = (234, 235, 200)
        self.flipped = False
        # Resizable: board stays square, centred. board_size = min(w, h).
        self.board_size = min(self.screenwidth, self.screenheight)
        self.board_x = (self.screenwidth - self.board_size) // 2
        self.board_y = (self.screenheight - self.board_size) // 2
        pygame.init()

    def display_screen(self):
        """Initialize a resizable game window."""
        self.screen = pygame.display.set_mode(
            [self.screenwidth, self.screenheight], pygame.RESIZABLE)
        pygame.display.set_caption('Chess')
        self.load_board_image()
        self.load_piece_images()
        self.redraw()

    def resize(self, width, height):
        """Call on VIDEORESIZE. Rescale board + pieces, keep 1:1 board ratio."""
        self.screenwidth = max(width, 400)
        self.screenheight = max(height, 400)
        self.screen = pygame.display.set_mode(
            [self.screenwidth, self.screenheight], pygame.RESIZABLE)
        self.board_size = min(self.screenwidth, self.screenheight)
        self.square_size = self.board_size // self.rows
        self.board_x = (self.screenwidth - self.board_size) // 2
        self.board_y = (self.screenheight - self.board_size) // 2
        self.load_board_image()
        self.load_piece_images()
        self.redraw()

    def load_board_image(self):
        file_path = os.path.join(self.boards_path, f"{self.board_theme}.png")
        if os.path.exists(file_path):
            image = pygame.image.load(file_path).convert()
            self.board_image = pygame.transform.smoothscale(
                image, (self.board_size, self.board_size))
        else:
            self.board_image = None

    def set_board_theme(self, theme):
        self.board_theme = theme
        self.load_board_image()
        self.redraw()

    def set_piece_theme(self, theme):
        self.piece_theme = theme
        self.image_path = os.path.join(self.pieces_path, self.piece_theme)
        self.load_piece_images()
        self.redraw()

    def draw_board(self, flip=True):
        self.screen.fill((30, 30, 30))
        if self.board_image is not None:
            self.screen.blit(self.board_image, (self.board_x, self.board_y))
        else:
            for row in range(self.rows):
                for col in range(self.cols):
                    color = self.light_square_color if (row + col) % 2 == 0 else self.dark_square_color
                    rect = (self.board_x + col * self.square_size,
                            self.board_y + row * self.square_size,
                            self.square_size, self.square_size)
                    pygame.draw.rect(self.screen, color, rect)
        if flip:
            pygame.display.flip()

    def load_piece_images(self):
        pieces = {
            'P': 'wp.png', 'N': 'wn.png', 'B': 'wb.png',
            'R': 'wr.png', 'Q': 'wq.png', 'K': 'wk.png',
            'p': 'bp.png', 'n': 'bn.png', 'b': 'bb.png',
            'r': 'br.png', 'q': 'bq.png', 'k': 'bk.png'
        }
        self.piece_images = {}
        for piece, filename in pieces.items():
            file_path = os.path.join(self.image_path, filename)
            if os.path.exists(file_path):
                image = pygame.image.load(file_path).convert_alpha()
                self.piece_images[piece] = pygame.transform.smoothscale(
                    image, (self.square_size, self.square_size))

    def draw_pieces(self, flip=True):
        for square, piece in self.board.piece_map().items():
            col = square % 8
            row = 7 - (square // 8)
            if self.flipped:
                col = 7 - col
                row = 7 - row
            x = self.board_x + col * self.square_size
            y = self.board_y + row * self.square_size
            piece_symbol = piece.symbol()
            if piece_symbol in self.piece_images:
                square_rect = pygame.Rect(x, y, self.square_size, self.square_size)
                self.screen.blit(
                    self.piece_images[piece_symbol],
                    self.piece_images[piece_symbol].get_rect(center=square_rect.center))
        if flip:
            pygame.display.flip()

    def redraw(self):
        """Redraw everything once, with a single flip. Use after resize / expose."""
        self.draw_board(flip=False)
        self.draw_pieces(flip=False)
        pygame.display.flip()

    def toggle_orientation(self):
        self.flipped = not self.flipped
        self.redraw()

    def get_square_info_and_piece_color(self, pos):
        x, y = pos
        if not (self.board_x <= x < self.board_x + self.board_size
                and self.board_y <= y < self.board_y + self.board_size):
            return None, None
        col = (x - self.board_x) // self.square_size
        row = 7 - ((y - self.board_y) // self.square_size)
        if self.flipped:
            col = 7 - col
            row = 7 - row
        square = chess.square(col, row)
        color = self.board.piece_at(square)
        if color is not None:
            color = 'white' if color.symbol().isupper() else 'black'
        return chess.square_name(square), color

    def move_piece(self, From, To, promotion=None):
        move_notation = From + To
        promotion = promotion.capitalize() if type(promotion) == str else None
        if promotion:
            promotion = promotion.capitalize()
            if promotion in self.promoting_piece:
                move_notation += self.promoting_piece[promotion]
        move = chess.Move.from_uci(move_notation)
        self.board.push(move)
        self.redraw()

    def undo(self):
        if self.board.move_stack:
            self.board.pop()
            self.redraw()

if __name__ == "__main__":
    board = chess.Board()
    visual = Visual(board)
    visual.display_screen()
    import time
    time.sleep(2)
    visual.move_piece('e2', 'e4')
    time.sleep(2)
