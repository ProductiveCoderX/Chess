# Chess

A desktop chess application built with Python, Pygame, and
[`python-chess`](https://python-chess.readthedocs.io/) with Stockfish engine
support.

## Features

- Player vs player, player vs computer, and computer vs computer modes
- Legal chess move validation and FEN support
- Stockfish engine with configurable search time and Elo rating
- Pawn promotion, castling, en passant, check, and game-over detection
- Mouse-based piece selection and movement
- Undo and redo with a fresh redo history after a new move
- Board rotation when playing black
- Chess piece images and move sound effects
- PGN loading support

## Requirements

- Windows
- Python 3.9 or newer
- Pygame
- python-chess

Install the dependencies:

```powershell
python -m pip install pygame python-chess
```

## Run

From the project directory:

```powershell
python main.py
```

## Project Structure

```text
Chess/
├── main.py
├── src/
│   ├── board.py
│   ├── engine.py
│   ├── pgn.py
│   ├── setting.py
│   ├── sound.py
│   └── visual.py
├── assets/
│   ├── images/
│   └── sounds/
├── database/
│   └── openings_fen.tsv
├── engines/
│   └── stockfish.exe
├── .github/
├── .vscode/
├── .gitignore
├── .gitattributes
└── README.md
```

## Controls

| Input | Action |
| --- | --- |
| Left mouse button | Select a piece and destination square |
| Left arrow | Undo the previous move |
| Right arrow | Redo the next previously undone move |
| Space | Pause or resume engine-driven play |
| Close window | Exit the application |

Making a new move after undoing clears the redo history.

## Configuration

The default game configuration is created in [main.py](main.py):

```python
game = main(
    Game_mode='Player vs Computer',
    color='White',
    elo=3190,
    engine_time=1
)
game.mainloop()
```

Supported game modes:

- `Player vs Player`
- `Player vs Computer`
- `Computer vs Computer`

The bundled Stockfish executable is located at `engines/stockfish.exe`.
