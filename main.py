import asyncio
import json
import math
import M5
import network
import ntptime
import random
import sys
import time

import avahw_display

from hardware import RTC

print("Running version:", sys.version)

# ================================
# ================================
# Helper Classes
# ================================
# ================================

class Config:
    def __init__(self):
        self.timezone = 'GMT+0'
        self.word_refresh_period_seconds = 3600
        self.wifi_credentials = {}

    def load(self):
        try:
            with open('/flash/environment.json') as f:
                data = json.load(f)
        except Exception as e:
            print("Couldn't load config file:", e)
            data = {}

        self.timezone = self._get_str_value_or_default(data, "TIME_ZONE", "GMT+0")
        self.word_refresh_period_seconds = self._get_int_value_or_default(data, "WORD_REFRESH_PERIOD_SECONDS", 1800)

        self.wifi_credentials = self._get_and_validate_wifi_dict(data, "WIFI")


    def _get_value_or_default(self, data, key, default):
        if (key not in data) or (data[key] is None):
            print(f"No value set for '{key}'. Using default '{default}'.")
            return default
        return data[key]

    def _get_str_value_or_default(self, data, key, default):
        val = self._get_value_or_default(data, key, default)
        if type(val) is not str:
            raise Exception(f"Invalid config value provided for key {key}. Expected string but got {type(val)}")
        return val

    def _get_int_value_or_default(self, data, key, default):
        val = self._get_value_or_default(data, key, default)
        if type(val) is not int:
            raise Exception(f"Invalid config value provided for key {key}. Expected int but got {type(val)}")
        return val

    def _get_and_validate_wifi_dict(self, data, key):
        val = self._get_value_or_default(data, key, {})
        if type(val) is not dict:
            raise Exception(f"Invalid config value provided for key {key}. Should be a dictionary of str:str (SSID: Password)")

        for k,v in val.items():
            if type(k) is not str:
                raise Exception(f"Invalid key provided for key 'WIFI.{k}'. Should be a string.")
            if type(v) is not str:
                raise Exception(f"Invalid value provided for key 'WIFI.{k}'. Should be a string.")

        return val


class BatteryMonitor:
    _reading_history = None
    _current_index = None
    _window_size = None

    def __init__(self, window = 15):
        self._reading_history = []
        self._current_index = 0

        self._window_size = window

    def determine_battery_level(self):
        latest_battery_level = M5.Power.getBatteryLevel()

        curr_readings = len(self._reading_history)

        if curr_readings < self._window_size:
            self._reading_history.append(latest_battery_level)
            curr_readings += 1
        else:
            self._reading_history[self._current_index] = latest_battery_level

            self._current_index = (self._current_index + 1) % self._window_size

    def get_last_battery_level(self):
        curr_readings = len(self._reading_history)
        return math.floor(sum(self._reading_history) / curr_readings)


class WifiHelper:
    _credentials = None
    _wlan_sta = None

    def __init__(self, config):
        self._credentials = config.wifi_credentials

        self._wlan_sta = network.WLAN(network.STA_IF)


    def try_connect(self):
        self._wlan_sta.active(True)

        print("Starting WiFi scan...")
        for sta_record in self._wlan_sta.scan():
            ssid = sta_record[0].decode()
            if not ssid:
                continue

            print(f"Found: {ssid}")
            if not (ssid in self._credentials):
                continue

            if self.connect_to_network_and_wait(ssid, self._credentials[ssid]):
                return True

        print("Could not find any known WiFi network")


    def connect_to_network_and_wait(self, ssid, password, timeout_seconds = 10):
        print(f"Trying to connect to '{ssid}'")

        res = self._wlan_sta.connect(ssid, password)

        connect_start_time = time.time()

        while not self._wlan_sta.isconnected():
            time.sleep(0.5)

            curr_time = time.time()
            if curr_time - connect_start_time >= timeout_seconds:
                print("Timed out trying to connect to WiFi")
                return False

        print("Connected to WiFi!")
        return True


    def print_info(self):
        print("==== WiFi Info ====")
        print(f"Connected: {self._wlan_sta.isconnected()}")
        (ip, subnet_mask, route, dns) = self._wlan_sta.ifconfig()
        print(f"IP:      {ip}")
        print(f"Subnet:  {subnet_mask}")
        print(f"Route:   {route}")
        print(f"DNS:     {dns}")
        print("===================")


    def disconnect(self):
        print("Disconnecting WiFi and deactivating adapter")
        try:
            self._wlan_sta.disconnect()
            self._wlan_sta.active(False)
        except Exception:
            pass


# ================================
# ================================
# Dictionary Helper Classes
# ================================
# ================================

class WordInfo:
    word: str = None

    phonetics: list[str] = None

    definitions: list[str] = None

    part_of_speech: str = None

    examples: list[str] = None

    def __init__(self, word: str, phonetics = [], definitions = [], examples = [], part_of_speech = None):
        self.word = word
        self.phonetics = phonetics or []
        self.definitions = definitions or []
        self.examples = examples or []
        self.part_of_speech = part_of_speech

    def add_definition(self, definition: str):
        self.definitions.append(definition)

    def add_phonetic(self, phonetic: str):
        self.phonetics.append(phonetic)

    def add_example(self, example: str):
        self.examples.append(example)

    def __str__(self):
        return "WordInfo<%s>" % self.word


class WordStore:
    _words_list = None

    _used_words = None

    def __init__(self):
        self._words_list = self._load_words()

        self._used_words = self._load_used_words()


    def next_word(self):
        if len(self._used_words) >= len(self._words_list):
            self._used_words.clear()

        available_words = [w for w in self._words_list if w.word not in self._used_words]
        print(f"{len(available_words)} words to choose from")

        chosen_word = random.choice(available_words)

        self._used_words.append(chosen_word.word)

        self._save_used_words(self._used_words)

        return chosen_word


    def _load_words(self):
        words = []
        with open('/flash/words.json', 'r') as f:
            word_dics = json.load(f)

            for word_str, o in word_dics.items():
                word = WordInfo(
                    o["word"],
                    o["phonetics"],
                    o["definitions"],
                    o["examples"],
                    o["part_of_speech"]
                )
                words.append(word)

        print(f"Loaded {len(words)} words")

        return words


    def _load_used_words(self):
        try:
            with open('/flash/used_words.json', 'r') as f:
                used_words = json.load(f)
                print(f"Loaded {len(used_words)} used words")
                return used_words
        except Exception as e:
            print(e)
            return []


    def _save_used_words(self, used_words):
        try:
            with open('/flash/used_words.json', 'w') as f:
                json.dump(used_words, f)
                print(f"Wrote {len(used_words)} used words")
        except Exception as e:
            print(e)


class WordHelper:
    def __init__(self):
        pass

# ================================
# ================================
# Event Handlers
# ================================
# ================================


def on_next_word_click(touch_event_args) -> bool:
    return choose_and_display_next_word()


# ================================
# ================================
# Helper methods
# ================================
# ================================

class State:
    # UI Elements
    ui = None
    label_word = None
    label_definition = None
    label_next_button = None
    label_usage_title = None
    label_usages = None

    # Helpers
    battery_monitor = None
    config = None
    wifi = None
    word_store = None

    # State
    last_word_refresh_time = None

    def __init__(self):
        self.last_word_refresh_time = 0

        # Load the word dictionary into memory
        self.word_store = WordStore()

        self.config = Config()
        self.config.load()

        self.battery_monitor = BatteryMonitor()
        self.wifi = WifiHelper(self.config)

state = State()


# ================================
# ================================
# Helper methods
# ================================
# ================================


def choose_and_display_next_word() -> bool:
    global state

    print("choose_and_display_next_word")

    random_word = state.word_store.next_word()
    state.last_word_refresh_time = time.time()

    definition_text = '\n'.join(random_word.definitions)
    usages_text = '\n'.join(random_word.examples)
    if len(usages_text) == 0:
        usages_text = "N/A"

    M5.Display.clear(0xffffff)

    M5.Display.startWrite()

    state.label_word.set_text(random_word.word)
    state.label_definition.set_text(definition_text)
    state.label_usage_title.set_position(state.label_usage_title.base_x, state.label_definition.y + state.label_definition.height)
    state.label_usages.set_text(usages_text, state.label_usages.x, state.label_usage_title.y + state.label_usage_title.height)

    state.ui.redraw()

    M5.Display.endWrite()

    return True


def format_datetime(localtime):
    return f"{localtime[0]:04d}-{localtime[1]:02d}-{localtime[2]:02d} {localtime[3]:02d}:{localtime[4]:02d}:{localtime[5]:02d}"


# ================================
# ================================
# Setup/Loop methods
# ================================
# ================================


def setup_ui():
    global state

    #End Write first in case there is one pending
    M5.Display.endWrite()

    M5.Display.startWrite()

    # Initialise the UI component
    state.ui = avahw_display.UserInterface(0, 0, M5.Display.width(), M5.Display.height())

    screen_width = M5.Display.width()
    screen_height = M5.Display.height()

    random_word = state.word_store.next_word()
    state.last_word_refresh_time = time.time()

    definition_text = '\n'.join(random_word.definitions)
    usages_text = '\n'.join(random_word.examples)
    if len(usages_text) == 0:
        usages_text = "N/A"

    # Display the title bar
    if state.ui.title_bar is None:
        state.ui.add_title_bar()

    # Label to display the current word
    state.label_word = avahw_display.EventLabel(
        state.ui,
        random_word.word,
        int(screen_width // 2),
        state.ui.title_bar.height + 5,
        1.0,
        0x000000,
        0xffffff,
        M5.Widgets.FONTS.Montserrat48,
        align = 'centre'
    )

    # Label to display the definition(s) of the word
    state.label_definition = avahw_display.WrappingLabel(
        state.ui,
        definition_text,
        int(screen_width // 2),
        state.label_word.base_y + state.label_word.height + 5,
        1.0,
        0x000000,
        0xffffff,
        M5.Widgets.FONTS.Montserrat24,
        screen_width,
        align = 'centre'
    )

    # "Usages" Label
    state.label_usage_title = avahw_display.EventLabel(
        state.ui,
        'Usages',
        int(screen_width // 2),
        state.label_definition.y + state.label_definition.height,
        1.0,
        0x000000,
        0xffffff,
        M5.Widgets.FONTS.Montserrat40,
        align = 'centre'
    )

    # Label to display the usages(s) of the word
    state.label_usages = avahw_display.WrappingLabel(
        state.ui,
        usages_text,
        int(screen_width // 2),
        state.label_usage_title.y + state.label_usage_title.height,
        1.0,
        0x000000,
        0xffffff,
        M5.Widgets.FONTS.Montserrat24,
        screen_width,
        align = 'centre'
    )

    # Label acting as the "next word" button
    state.label_next_button = avahw_display.EventLabel(
        state.ui,
        "Next",
        screen_width,
        screen_height - M5.Display.fontHeight(M5.Widgets.FONTS.Montserrat40),
        1.0,
        0xffffff,
        0x888888,
        M5.Widgets.FONTS.Montserrat40,
        align = 'right'
    )
    state.label_next_button.onclick.subscribe(on_next_word_click)

    M5.Display.endWrite()


def setup():
    global state

    # Basic setup
    M5.begin()
    M5.Widgets.fillScreen(0xeeeeee)
    M5.Display.setRotation(1)

    M5.Display.setBrightness(100)

    setup_ui()


async def refresh_display_loop():
    global state

    # Update when the refresh period elapses
    curr_time = time.time()
    if curr_time - state.last_word_refresh_time > state.config.word_refresh_period_seconds:
        choose_and_display_next_word()


async def update_time_indicator_loop():
    global state

    state.ui.title_bar.update_time()


async def touch_event_loop():
    global state

    state.ui.trigger_touch_events()

    M5.update()


async def battery_measurement_loop():
    global state

    battery_level = state.battery_monitor.determine_battery_level()


async def battery_display_loop():
    global state

    battery_level = state.battery_monitor.get_last_battery_level()

    battery_level_str = f"{str(battery_level):>3}"

    state.ui.title_bar.set_battery_percentage(battery_level_str)


async def try_ntp_sync():
    global state

    rtc = RTC()

    # Fake time for debugging
    # rtc.init((2026, 9, 6, 0, 0, 0, 0, 0))

    print(f"Setting time zone to '{state.config.timezone}'")
    time.timezone(state.config.timezone)

    if not state.wifi.try_connect():
        state.wifi.disconnect()
        print("Skipping NTP sync as WiFi is not available")
        return

    state.wifi.print_info()

    print("Trying NTP sync")
    print(f"Time before sync: {format_datetime(time.localtime())}")

    try:
        ntp = ntptime.settime()
    except Exception as e:
        print("Error fetching NTP time:", e)

    print(f"Time after sync:  {format_datetime(time.localtime())}")

    state.wifi.disconnect()


async def run_periodically(period_ms, method, *args, **kwargs):
    while True:
        await asyncio.sleep_ms(period_ms)

        await method(*args, **kwargs)


async def main():
    setup()

    await try_ntp_sync()

    battery_measure_task = asyncio.create_task(
        run_periodically(period_ms = 100, method = battery_measurement_loop)
    )

    battery_display_task = asyncio.create_task(
        run_periodically(period_ms = 30_000, method = battery_display_loop)
    )

    touch_events_task = asyncio.create_task(
        run_periodically(period_ms = 2, method = touch_event_loop)
    )

    time_display_task = asyncio.create_task(
        run_periodically(period_ms = 1000, method = update_time_indicator_loop)
    )

    refresh_display_task = asyncio.create_task(
        run_periodically(period_ms = 3000, method = refresh_display_loop)
    )

    await asyncio.gather(
        battery_display_task,
        battery_measure_task,
        touch_events_task,
        time_display_task,
        refresh_display_task,
    )

def start():
    try:
        asyncio.run(main())
    except (Exception, KeyboardInterrupt, asyncio.CancelledError) as e:
        try:
            from utility import print_error_msg
            print_error_msg(e)
        except ImportError:
            print("please update to latest firmware")

if __name__ == '__main__':
    start()