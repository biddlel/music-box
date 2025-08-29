# menu_engine.py
import time
import threading
from PIL import Image, ImageDraw, ImageFont
from luma.core.interface.serial import spi
from luma.oled.device import ssd1309
from gpiozero import RotaryEncoder, Button

# -------- Device setup (adapt pins/spi/i2c for your module) ----------
serial = spi(device=0, port=0)
device = ssd1309(serial)   # or ssd1306 / sh1106 depending on controller
W, H = device.width, device.height
font = ImageFont.load_default()

# -------- Menu data & state ----------
menu = [
    ("Now Playing", "screen"),
    ("Play/Pause", "action"),
    ("Tracks", "menu"),
    ("Volume", "screen"),
    ("Sleep Timer", "menu"),
    ("Settings", "menu"),
    ("Shutdown", "action")
]

# example tracks (you'll enumerate mp3s from a folder in the real app)
tracks = ["S03E01 - Those Lazy Hazy...", "S03E02 - Another Episode.mp3", "S03E03 - Example.mp3"]

class MenuEngine:
    def __init__(self, device):
        self.dev = device
        self.index = 0               # menu cursor index
        self.offset = 0              # pagination offset
        self.items_per_page = 3
        self.current_screen = "menu" # or 'now_playing' etc
        self.playing = False
        self.track_index = 0
        self.volume = 80
        self.display_wake = True
        self.last_input = time.time()
        self.marquee_pos = 0
        self.marquee_ts = time.time()

    # ---------- Rendering helpers ----------
    def render_menu(self):
        img = Image.new('1', (W, H))
        draw = ImageDraw.Draw(img)
        title = "Main Menu"
        draw.text((0,0), title, font=font, fill=255)
        start = self.offset
        for i in range(self.items_per_page):
            idx = start + i
            y = 12 + i*16
            if idx < len(menu):
                prefix = ">" if idx == self.index else " "
                draw.text((0, y), f"{prefix} {menu[idx][0]}", font=font, fill=255)
        self.dev.display(img)

    def render_now_playing(self):
        img = Image.new('1', (W,H))
        d = ImageDraw.Draw(img)
        # top: play icon + title (marquee)
        title = tracks[self.track_index]
        # marquee only if too long
        max_chars = 18
        if len(title) > max_chars:
            # run marquee at ~6 chars/sec
            now = time.time()
            if now - self.marquee_ts > 0.18:
                self.marquee_pos = (self.marquee_pos + 1) % (len(title)+4)
                self.marquee_ts = now
            disp = (title + "    ")[self.marquee_pos:self.marquee_pos + max_chars]
        else:
            disp = title
        icon = "▶" if self.playing else "⏸"
        d.text((0,0), f"{icon} {disp}", font=font, fill=255)
        # second line: subtitle / artist (static)
        d.text((0,16), "Gilmore Girls", font=font, fill=255)
        # progress bar (example)
        # draw bar background
        bar_y = 40
        d.rectangle((0, bar_y, W-1, bar_y+6), outline=255, fill=0)
        # progress (fake fraction here)
        frac = 0.22
        fill_w = int((W-2) * frac)
        d.rectangle((1, bar_y+1, 1+fill_w, bar_y+5), outline=255, fill=255)
        # time text
        d.text((0, bar_y+8), "01:12 / 29:58", font=font, fill=255)
        # volume & sleep mini
        d.text((70, bar_y+8), f"Vol:{self.volume}%", font=font, fill=255)
        self.dev.display(img)

    # update main loop to render current screen
    def refresh(self):
        if self.current_screen == "menu":
            self.render_menu()
        elif self.current_screen == "now_playing":
            self.render_now_playing()
        elif self.current_screen == "volume":
            self.render_volume()
        # add other screens...

    # ---------- interaction ----------
    def rotate(self, direction):
        # direction: +1 or -1 (clockwise -> +1)
        self.last_input = time.time()
        if self.current_screen == "menu":
            self.index = (self.index + direction) % len(menu)
            # ensure offset follows index for paging
            page = self.index // self.items_per_page
            self.offset = page * self.items_per_page
        elif self.current_screen == "volume":
            self.volume = max(0, min(100, self.volume + (5 * direction)))
        # other modes...
        self.refresh()

    def press(self):
        # select
        self.last_input = time.time()
        if self.current_screen == "menu":
            label, typ = menu[self.index]
            if label == "Now Playing":
                self.current_screen = "now_playing"
            elif label == "Play/Pause":
                self.playing = not self.playing
            elif label == "Tracks":
                self.current_screen = "tracks"
            elif label == "Volume":
                self.current_screen = "volume"
            elif label == "Sleep Timer":
                self.current_screen = "set_sleep"
            elif label == "Shutdown":
                # call shutdown callback outside
                pass
        elif self.current_screen == "now_playing":
            # press in now playing toggles play/pause
            self.playing = not self.playing
        self.refresh()

    def long_press(self):
        # go back to menu
        self.current_screen = "menu"
        self.refresh()

    # ---------- some extra screens ----------
    def render_volume(self):
        img = Image.new('1', (W,H))
        d = ImageDraw.Draw(img)
        d.text((0,0), "Volume", font=font, fill=255)
        # big bar
        d.rectangle((0, 20, W-1, 38), outline=255, fill=0)
        fill_w = int((W-2) * (self.volume/100.0))
        d.rectangle((1, 21, 1+fill_w, 37), outline=255, fill=255)
        d.text((0, 46), f"{self.volume}%", font=font, fill=255)
        self.dev.display(img)

    # run a small background to auto-sleep display after inactivity
    def start_sleep_watcher(self, timeout_sec=60):
        def loop():
            while True:
                if time.time() - self.last_input > timeout_sec:
                    try:
                        self.dev.clear()
                    except:
                        pass
                else:
                    # refresh periodic dynamic screens
                    self.refresh()
                time.sleep(0.5)
        t = threading.Thread(target=loop, daemon=True)
        t.start()

# ------- wiring for encoders / buttons ----------
# adapt pins as required
enc = RotaryEncoder(a=17, b=18, max_steps=1000000)
btn = Button(27, hold_time=1.0)

engine = MenuEngine(device)
engine.refresh()
engine.start_sleep_watcher(timeout_sec=60)

# wiring events
def rot_cb():
    steps = enc.steps
    if steps > 0:
        engine.rotate(+1)
    elif steps < 0:
        engine.rotate(-1)
    enc.steps = 0

def press_cb():
    engine.press()

def long_cb():
    engine.long_press()

enc.when_rotated = rot_cb
btn.when_pressed = press_cb
btn.when_held = long_cb

# keep running
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    device.clear()
