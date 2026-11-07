import pygame
import os

class sound:
    def __init__(self):
        self.sound_path = r'assets\sounds'
    
    def play(self, audio):
        audio = pygame.mixer.Sound(os.path.join(self.sound_path,audio+'.mp3'))
        audio.play()
