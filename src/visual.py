from typing import Literal
import pygame
import chess
import os

board_theme = Literal['8_Bit', 'Bases', 'Blue', 'Brown', 'Bubblegum', 'Burled_Wood', 'Checkers', 'Chess Event Naroditsky Memorial', 'Chess Event-Esport World Cup 2026', 'Chess The Musical', 'Dark Blue', 'Dash', 'Glass', 'Graffiti', 'Green', 'Icy_Sea', 'Light', 'Lolz', 'Marble', 'Metal', 'Neon', 'Newspaper', 'Orange', 'Parchment', 'Pink', 'Purple', 'Red', 'Sand', 'Sky And Sea.Jpg', 'Sky', 'Stone', 'Tan', 'Tournament', 'Translucent', 'Walnut', 'Wood']
piece_theme = Literal['3D_Chesskid', '3D_Plastic', '3D_Staunton', '3D_Wood', '8_Bit', 'Alpha', 'Bases', 'Blindfold', 'Book', 'Bubblegum', 'Cases', 'Classic', 'Club', 'Condal', 'Dash', 'Game_Room', 'Glass', 'Gothic', 'Graffiti', 'Icy_Sea', 'Light', 'Lolz', 'Luca', 'Marble', 'Maya', 'Metal', 'Modern', 'Nature', 'Neo', 'Neon', 'Neo_Angle', 'Neo_Wood', 'Newspapaer', 'Ocean', 'Sky', 'Space', 'Tigers', 'Tournament', 'Wood']

class Visual:
    def __init__(self, chess_board, board_theme: board_theme="Green", piece_theme: piece_theme="Classic"):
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
        self.board_size = min(self.screenwidth, self.screenheight)
        self.board_x = (self.screenwidth - self.board_size) // 2
        self.board_y = (self.screenheight - self.board_size) // 2
        self.selected_square = None
        self.drag_piece = None
        self.drag_pos = None
        self.drag_from = None
        pygame.init()

    def display_screen(self):
        self.screen = pygame.display.set_mode([self.screenwidth, self.screenheight], pygame.RESIZABLE)
        pygame.display.set_caption('Chess')
        self.load_board_image()
        self.load_piece_images()
        self.redraw()

    def resize(self, width, height):
        self.screenwidth = max(width, 400)
        self.screenheight = max(height, 400)
        self.screen = pygame.display.set_mode([self.screenwidth, self.screenheight], pygame.RESIZABLE)
        self.board_size = min(self.screenwidth, self.screenheight)
        self.square_size = self.board_size // self.rows
        self.board_x = (self.screenwidth - self.board_size) // 2
        self.board_y = (self.screenheight - self.board_size) // 2
        self.load_board_image()
        self.load_piece_images()
        self.redraw()

    def load_board_image(self):
        fp = os.path.join(self.boards_path, f"{self.board_theme}.png")
        if os.path.exists(fp):
            img = pygame.image.load(fp).convert()
            self.board_image = pygame.transform.smoothscale(img, (self.board_size, self.board_size))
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
                    pygame.draw.rect(self.screen, color, (self.board_x + col * self.square_size, self.board_y + row * self.square_size, self.square_size, self.square_size))
        if flip:
            pygame.display.flip()

    def load_piece_images(self):
        pieces = {'P': 'wp.png', 'N': 'wn.png', 'B': 'wb.png', 'R': 'wr.png', 'Q': 'wq.png', 'K': 'wk.png',
                  'p': 'bp.png', 'n': 'bn.png', 'b': 'bb.png', 'r': 'br.png', 'q': 'bq.png', 'k': 'bk.png'}
        self.piece_images = {}
        for piece, filename in pieces.items():
            fp = os.path.join(self.image_path, filename)
            if os.path.exists(fp):
                img = pygame.image.load(fp).convert_alpha()
                self.piece_images[piece] = pygame.transform.smoothscale(img, (self.square_size, self.square_size))

    def draw_pieces(self, flip=True):
        for square, piece in self.board.piece_map().items():
            if square == self.drag_from and self.drag_piece is not None:
                continue
            col = square % 8
            row = 7 - (square // 8)
            if self.flipped:
                col = 7 - col
                row = 7 - row
            x = self.board_x + col * self.square_size
            y = self.board_y + row * self.square_size
            sym = piece.symbol()
            if sym in self.piece_images:
                r = pygame.Rect(x, y, self.square_size, self.square_size)
                self.screen.blit(self.piece_images[sym], self.piece_images[sym].get_rect(center=r.center))
        if flip:
            pygame.display.flip()

    def redraw(self):
        self.draw_board(flip=False)
        self.draw_pieces(flip=False)
        self.draw_highlights(flip=False)
        self.draw_dragged_piece(flip=False)
        pygame.display.flip()

    def square_from_pos(self, pos):
        square, _ = self.get_square_info_and_piece_color(pos)
        return square

    def legal_destinations(self, from_name):
        if from_name is None:
            return []
        try:
            fs = chess.parse_square(from_name)
        except ValueError:
            return []
        return [chess.square_name(m.to_square) for m in self.board.legal_moves if m.from_square == fs]

    def start_drag(self, pos):
        square = self.square_from_pos(pos)
        if square is None:
            return None
        # DESTINATION-FIRST: if a piece is already selected, this click is
        # a destination attempt, not "pick up whatever is here".
        if self.selected_square is not None:
            src = chess.square_name(self.selected_square)
            if square in self.legal_destinations(src):
                # Legal dest, incl. capture on opponent piece: do NOT pick up
                # the opponent piece. Keep selection for main.py to move src->square.
                self.drag_from = None
                return square
            piece_here = self.board.piece_at(chess.parse_square(square))
            if piece_here is None:
                # Clicked empty, non-legal square -> deselect, hide dots (BUG 1 fix)
                self.selected_square = None
                self.drag_from = None
                self.drag_piece = None
                self.drag_pos = None
                self.redraw()
                return None
            if piece_here.color != self.board.turn:
                # Opponent piece, not a legal capture -> deselect, hide dots
                self.selected_square = None
                self.drag_from = None
                self.drag_piece = None
                self.drag_pos = None
                self.redraw()
                return None
            # Own other piece -> fall through, select it instead.
        piece = self.board.piece_at(chess.parse_square(square))
        if piece is None:
            self.drag_from = None
            return square
        # Only pick up your own piece (not opponent's) for dragging.
        if piece.color != self.board.turn:
            return None
        self.drag_from = chess.parse_square(square)
        self.selected_square = self.drag_from
        self.drag_piece = piece
        self.drag_pos = pos
        self.redraw()
        return square

    def update_drag(self, pos):
        if self.drag_piece is not None:
            self.drag_pos = pos
            self.redraw()

    def end_drag(self, pos):
        if self.drag_piece is None:
            return None
        from_sq = self.drag_from
        self.drag_piece = None
        self.drag_pos = None
        to_square = self.square_from_pos(pos)
        if to_square is None or from_sq is None:
            self.redraw()
            return None
        to_sq = chess.parse_square(to_square)
        if to_sq == from_sq:
            self.redraw()
            return None
        self.selected_square = None
        self.redraw()
        return (chess.square_name(from_sq), to_square)

    def draw_highlights(self, flip=True):
        if self.selected_square is None:
            return
        col = self.selected_square % 8
        row = 7 - (self.selected_square // 8)
        if self.flipped:
            col = 7 - col
            row = 7 - row
        pygame.draw.rect(self.screen, (255, 213, 79),
                         pygame.Rect(self.board_x + col * self.square_size, self.board_y + row * self.square_size, self.square_size, self.square_size), 4)
        for dest in self.legal_destinations(chess.square_name(self.selected_square)):
            sq = chess.parse_square(dest)
            c = sq % 8
            r = 7 - (sq // 8)
            if self.flipped:
                c = 7 - c
                r = 7 - r
            cx = self.board_x + c * self.square_size + self.square_size // 2
            cy = self.board_y + r * self.square_size + self.square_size // 2
            if self.board.piece_at(sq) is not None:
                pygame.draw.circle(self.screen, (255, 0, 0), (cx, cy), self.square_size // 2 - 4, 4)
            else:
                pygame.draw.circle(self.screen, (0, 0, 0), (cx, cy), self.square_size // 6)
        if flip:
            pygame.display.flip()

    def draw_dragged_piece(self, flip=True):
        if self.drag_piece is None or self.drag_pos is None:
            return
        sym = self.drag_piece.symbol()
        if sym not in self.piece_images:
            return
        img = self.piece_images[sym]
        self.screen.blit(img, img.get_rect(center=self.drag_pos))
        if flip:
            pygame.display.flip()

    def toggle_orientation(self):
        self.flipped = not self.flipped
        self.redraw()

    def get_square_info_and_piece_color(self, pos):
        x, y = pos
        if not (self.board_x <= x < self.board_x + self.board_size and self.board_y <= y < self.board_y + self.board_size):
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
        if promotion and promotion in self.promoting_piece:
            move_notation += self.promoting_piece[promotion]
        self.board.push(chess.Move.from_uci(move_notation))
        self.selected_square = None
        self.drag_piece = None
        self.drag_pos = None
        self.drag_from = None
        self.redraw()

    def undo(self):
        if self.board.move_stack:
            self.board.pop()
            self.selected_square = None
            self.drag_piece = None
            self.drag_pos = None
            self.drag_from = None
            self.redraw()

if __name__ == "__main__":
    board = chess.Board()
    visual = Visual(board)
    visual.display_screen()
    import time
    time.sleep(2)
    visual.move_piece('e2', 'e4')
    time.sleep(2)
