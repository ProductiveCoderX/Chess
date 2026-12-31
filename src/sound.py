from typing import Literal
import pygame
import os

sound_theme = Literal['Beat', 'Chess_The_Musical', 'Default', 'Lolz', 'Marble', 'Metal', 'Nature', 'Newspaper', 'Pebbles', 'RuneScape_-_Bentnoze', 'RuneScape_-_Bob_the_Cat', 'RuneScape_-_Sliske', 'RuneScape_-_Vannaka', 'Silly', 'Space']

class Sound:
    def __init__(self, sound_theme: sound_theme='Default'):
        self.sound_theme = sound_theme
        self.sound_path = r'assets\sounds'
    
    def play(self, audio):
        if os.path.exists(os.path.join(self.sound_path, self.sound_theme, f'{audio}.mp3')):
            audio = pygame.mixer.Sound(os.path.join(self.sound_path, self.sound_theme, f'{audio}.mp3'))
        else:
            audio = pygame.mixer.Sound(os.path.join(self.sound_path, 'default', f'{audio}.mp3'))
        audio.play()
