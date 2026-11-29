import asyncio
import M5
import math
import time

# ================================
# ================================
# Helper Classes
# ================================
# ================================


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


class _TextWrapper:
    def __init__(self):
        pass

    def get_characters_to_pixel_width(self, seq, font, max_width_pixels):
        # Build the next line to return
        res = ''
        # Add characters until the line would exceed the maximum length
        while len(seq) > 0:
            if M5.Display.textWidth(res + seq[0], font) > max_width_pixels:
                break
            res += seq[0]
            seq = seq[1:]
        return res


    def get_words_to_pixel_width(self, line_words, font, max_width_pixels):
        # Build the next line to return
        section = ''
        is_start_of_line = True
        # Add words until the line would exceed the maximum length
        while len(line_words) > 0:
            # Add spaces before words but not at the start of the line
            next_section = ''
            if not is_start_of_line:
                next_section += ' '
            is_start_of_line = False

            next_section += line_words[0]

            if M5.Display.textWidth(section + next_section, font) > max_width_pixels:
                return section

            section += next_section
            line_words.pop(0)

        return section


    def split_text_to_lines(self, full_text, font, max_width_pixels):
        # Split to 2D list of lines and words
        all_lines = (l.split() for l in full_text.split('\n'))
        all_lines = (l for l in all_lines if len(l) > 0)
        all_lines = list(all_lines)

        is_start_of_line = False

        while len(all_lines) > 0:
            # Take the first non-empty line
            if len(all_lines[0]) == 0:
                all_lines.pop(0)
                if len(all_lines) == 0:
                    # End the generator if there are no more lines
                    return

            # Build the next line to return
            line_words = all_lines[0]
            section = self.get_words_to_pixel_width(line_words, font, max_width_pixels)

            # If the next word is longer than the current line length
            # Trim and return
            if len(section) == 0:
                section = self.get_characters_to_pixel_width(line_words[0], font, max_width_pixels)
                line_words[0] = line_words[0][len(section):]

            yield section
            is_start_of_line = True


    def calculate_height_for_multiline_text(self, text, font, max_width_pixels):
        lines = self.split_text_to_lines(text, font, max_width_pixels)
        font_height = M5.Display.fontHeight(font)
        return len(list(lines)) * font_height

# ================================
# ================================
# Event Classes
# ================================
# ================================

class EventArgs:
    sender = None

    def __init__(self, sender):
        self.sender = sender

class TouchEventArgs(EventArgs):
    point_x = None
    point_y = None

    def __init__(self, sender, point_x, point_y):
        super().__init__(sender)

        self.point_x = point_x
        self.point_y = point_y

class EventResponse:
    event_triggered = False
    prevent_propagation = False

    def __init__(self):
        self.event_triggered = False
        self.prevent_propagation = False

"""
Abstraction class handling registering and triggering event handlers.
Each controller may have a conditional trigger, triggering event handlers only if this returns True.
"""
class EventController:
    _event_handlers = None

    _trigger_conditional = None

    def __init__(self, trigger_conditional = None):
        self._event_handlers = []
        self._trigger_conditional = trigger_conditional

    def subscribe(self, event_handler):
        self._event_handlers.append(event_handler)

    def trigger(self, event_args):
        response = EventResponse()

        if self._trigger_conditional is not None:
            if not self._trigger_conditional(event_args):
                return response

        response.event_triggered = True

        for handler in self._event_handlers:
            if handler(event_args):
                response.prevent_propagation = True
                break

        return response

# ================================
# ================================
# Custom UI Elements
# ================================
# ================================

"""
Class representing the base layer of the display.
Other event elements are registered against this class, allowing for centralised event handling.
"""
class UserInterface:
    _all_elements = None

    title_bar = None
    background_onclick = None

    x = None
    y = None
    width = None
    height = None

    def __init__(self, x, y, width, height):
        self._all_elements = []

        self.background_onclick = EventController(lambda x: True)

        self.x = x
        self.y = y
        self.width = width
        self.height = height


    def add_title_bar(self, battery_monitor):
        self.title_bar = TitleBar(
            ui = self,
            battery_monitor = battery_monitor,
            fg_color = 0xffffff,
            bg_color = 0x000000,
            font = M5.Widgets.FONTS.Montserrat24,
            display_width = self.width,
            initial_time = time.localtime(),
            initial_coords = (self.width, self.height)
        )

    def add_element(self, element):
        self._all_elements.append(element)

    def remove_element_or_none(self, element):
        if element is None:
            return

        self._all_elements.remove(element)

    def trigger_touch_events(self):
        M5.Display.startWrite()

        for touch_index in range(M5.Touch.getCount()):
            (deltaX, deltaY, distanceX, distanceY, isPressed, wasPressed, wasClicked, isReleased, wasReleased, isHolding, wasHold) = M5.Touch.getDetail(touch_index)

            if not wasReleased:
                continue

            touch_x = M5.Touch.getX()
            touch_y = M5.Touch.getY()

            if not self.title_bar is None:
                M5.Display.startWrite()
                self.title_bar.set_coords(touch_x, touch_y)
                M5.Display.endWrite()

            self.trigger_onclick_event(touch_x, touch_y)

        M5.Display.endWrite()


    def trigger_onclick_event(self, point_x, point_y):
        was_triggered = False

        event_args = TouchEventArgs(None, point_x, point_y)

        for element in self._all_elements:
            # Skip UI elements without an onclick event handler
            if not hasattr(element, 'onclick'): continue

            # Trigger the event
            event_args.sender = element
            response = element.onclick.trigger(event_args)

            # Mark this event as actioned so the background doesn't also trigger
            was_triggered = was_triggered or response.event_triggered

            # End here if required
            if response.prevent_propagation:
                return

        # Trigger the background event if no other events were triggered
        if not was_triggered:
            event_args.sender = self
            self.background_onclick.trigger(event_args)


    def redraw(self):
        for element in self._all_elements:
            element.redraw()


"""
Abstract class representing a UI element which supports OnClick events.
"""
class _EventElement:
    x = 0
    y = 0
    width = 0
    height = 0

    onclick = None

    def __init__(self, x, y, width, height):
        self.x = x
        self.y = y
        self.width = width
        self.height = height

        self.onclick = EventController(self._should_trigger_click_event)

    def contains_point(self, x, y):
        x -= self.x
        y -= self.y

        if x < 0: return False
        if y < 0: return False
        if x > self.width: return False
        if y > self.height: return False
        return True

    def _should_trigger_click_event(self, event_args):
        return self.contains_point(event_args.point_x, event_args.point_y)


"""
A rectangular UI element.
Provides OnClick event handling.
"""
class EventRectangle(_EventElement):
    rectangle = None

    def __init__(self, ui, x, y, width, height, bg_color):
        super().__init__(x, y, width, height)

        self.bg_color = bg_color

        self.rectangle = M5.Widgets.Rectangle(
            x, y,
            width, height,
            bg_color,
            bg_color,
        )

        ui.add_element(self)
        self.redraw()

    def set_size(self, width, height):
        self.rectangle.setSize(w = width, h = height)

        self.width = width
        self.height = height

    def redraw(self):
        self.rectangle = M5.Widgets.Rectangle(
            self.x, self.y,
            self.width, self.height,
            self.bg_color,
            self.bg_color,
        )


"""
A label (text) UI element.
Provides OnClick event handling, as well as text alignment.
"""
class EventLabel(_EventElement):
    label = None

    base_x = 0
    base_y = 0

    x = 0
    y = 0

    text = None
    font = None
    scale = None

    _text_alignment = None

    def __init__(self, ui, text, x, y, scale, fg_color, bg_color, font, align):
        self.font = font
        self.text = text
        self._text_alignment = align

        self.scale = scale
        self.fg_color = fg_color
        self.bg_color = bg_color

        text_width = M5.Display.textWidth(self.text, self.font)
        line_height = M5.Display.fontHeight(self.font)

        super().__init__(x, y, text_width, line_height)
        self.base_x = x
        self.base_y = y
        self._set_coords(x, y)

        self.label = M5.Widgets.Label(
            text,
            self.x, self.y,
            scale,
            fg_color,
            bg_color,
            font,
        )

        ui.add_element(self)
        self.redraw()


    def set_text(self, text, x = None, y = None):
        self.text = text
        x = x or self.base_x
        y = y or self.base_y

        self._set_coords(x, y)

        self.width = M5.Display.textWidth(self.text, self.font)
        self.height = M5.Display.fontHeight(self.font)


    def set_position(self, x, y):
        self.set_text(self.text, x, y)


    def redraw(self):
        self.label = M5.Widgets.Label(
            self.text,
            self.x, self.y,
            self.scale,
            self.fg_color,
            self.bg_color,
            self.font,
        )

    def contains_point(self, x, y):
        x -= self.x
        y -= self.y

        if x < 0: return False
        if y < 0: return False
        if x > self.width: return False
        if y > self.height: return False
        return True


    def _set_coords(self, x, y):
        text_width = M5.Display.textWidth(self.text, self.font)

        self.base_x = x
        self.base_y = y

        if self._text_alignment == 'left':
            self.x = self.base_x
            self.y = self.base_y
        elif self._text_alignment == 'centre':
            self.x = self.base_x - (text_width // 2)
            self.y = self.base_y
        elif self._text_alignment == 'right':
            self.x = self.base_x - text_width
            self.y = self.base_y
        else:
            raise Exception(f"Unknown horizontal alignment: '{self._text_alignment}'")

"""
A label (text) UI element which supports wrapping text at maximum width and at line breaks.
Provides OnClick event handling, as well as text alignment.
"""
class WrappingLabel(_EventElement):
    text = None
    font = None
    scale = None

    fg_color = None
    bg_color = None

    max_width_pixels = None

    _labels = None

    _text_alignment = 'left'

    _text_wrapper = None

    _ui = None

    _text = None

    def __init__(self, ui, text, x, y, scale, fg_color, bg_color, font, max_width_pixels, align):
        self._text_wrapper = _TextWrapper()

        super().__init__(x, y, None, None)

        self.text = ''
        self.font = font
        self.scale = scale
        self.max_width_pixels = max_width_pixels
        self._text_alignment = align

        self.fg_color = fg_color
        self.bg_color = bg_color

        self._labels = []

        self._ui = ui
        self._ui.add_element(self)

        self.set_text(text)

        self.redraw()


    def contains_point(self, x, y):
        return any(label.contains_point(x, y) for label in self._labels)


    def set_max_width(self, max_width_pixels):
        self.max_width_pixels = max_width_pixels
        self.set_text(self.text)


    def set_position(self, x, y):
        self.set_text(self.text, x, y)


    def set_text(self, text, x = None, y = None):
        self.x = x or self.x
        self.y = y or self.y

        line_height = M5.Display.fontHeight(self.font)
        self._text = list(self._text_wrapper.split_text_to_lines(text, self.font, self.max_width_pixels))

        self.height = line_height * len(self._text)
        self.width = self.max_width_pixels


    def redraw(self):
        line_height = M5.Display.fontHeight(self.font)

        while len(self._labels) > 0:
            label = self._labels.pop(0)
            self._ui.remove_element_or_none(label)

        for i, j in enumerate(self._text):
            self._create_label(self._text[i], self.x, self.y + (i * line_height))


    def _create_label(self, text, x_pos, y_pos):
        label = EventLabel(
            self._ui,
            text,
            x_pos,
            y_pos,
            self.scale,
            self.fg_color,
            self.bg_color,
            self.font,
            self._text_alignment
        )

        self._labels.append(label)


class TitleBar:
    event_label_coords = None
    background_rectangle = None
    event_label_battery = None
    event_label_time = None

    x = 0
    y = 0
    width = None
    height = 0

    font = None

    bg_color = None
    fg_color = None

    _cur_battery_level = None
    _cur_coords_x = None
    _cur_coords_y = None
    _cur_time = None

    def __init__(self, ui, battery_monitor, fg_color, bg_color, font, display_width, initial_time, initial_coords):
        # Initialise properties
        self.font = font
        self.bg_color = bg_color
        self.fg_color = fg_color
        self.height = M5.Display.fontHeight(font)
        self.width = display_width

        self._battery_monitor = battery_monitor

        # Create background rectangle
        self.background_rectangle = EventRectangle(
            ui,
            self.x,
            self.y,
            self.width,
            self.height,
            bg_color,
        )

        # Create coords label on the left
        self.event_label_coords = EventLabel(
            ui,
            self._format_coords_for_display(*initial_coords),
            self.x,
            0,
            1.0,
            fg_color,
            bg_color,
            font,
            align = 'left'
        )

        # Create time label in the middle
        self.event_label_time = EventLabel(
            ui,
            self._format_time_for_display(initial_time),
            int((self.x + self.width) // 2),
            0,
            1.0,
            fg_color,
            bg_color,
            font,
            align = 'centre'
        )

        # Create battery label on the right
        self.event_label_battery = EventLabel(
            ui,
            "NA%",
            self.x + self.width,
            0,
            1.0,
            fg_color,
            bg_color,
            font,
            align = 'right'
        )

        ui.add_element(self)

        self.redraw()


    def set_battery_percentage(self, battery_level):
        self.event_label_battery.set_text(self._format_battery_level_for_display(battery_level))

        if battery_level != self._cur_battery_level:
            self._redraw_with_write_wrapping()

        self._cur_battery_level = battery_level


    def _format_battery_level_for_display(self, battery_level):
        return f"{battery_level}%"


    def set_coords(self, point_x, point_y):
        self.event_label_coords.set_text(self._format_coords_for_display(point_x, point_y))

        if point_x != self._cur_coords_x and point_y != self._cur_coords_y:
            self._redraw_with_write_wrapping()

        self._cur_coords_x = point_x
        self._cur_coords_y = point_y


    def _format_coords_for_display(self, point_x, point_y):
        return f"({point_x}, {point_y})"


    def update_time(self):
        local_time = time.localtime()
        time_str = self._format_time_for_display(local_time)
        self.event_label_time.set_text(time_str)

        if time_str != self._cur_time:
            self._redraw_with_write_wrapping()

        self._cur_time = time_str


    def _format_time_for_display(self, local_time):
        (year, month, month_day, hour, minute, second, week_day, year_day) = local_time

        return f"{hour:02}:{minute:02}"


    def redraw(self):
        self.background_rectangle.redraw()
        self.event_label_coords.redraw()
        self.event_label_battery.redraw()
        self.event_label_time.redraw()


    def _redraw_with_write_wrapping(self):
        M5.Display.startWrite()
        self.redraw()
        M5.Display.endWrite()


    # Periodic Tasks

    async def update_time_indicator_loop(self):
        self.update_time()


    async def battery_measurement_loop(self):
        battery_level = self._battery_monitor.determine_battery_level()


    async def battery_display_loop(self):
        battery_level = self._battery_monitor.get_last_battery_level()

        battery_level_str = f"{str(battery_level):>3}"

        self.set_battery_percentage(battery_level_str)


# ================================
# ================================
# Task Management
# ================================
# ================================

class CancellationToken:
    is_cancelled = False

    def __init__(self):
        self.is_cancelled = False

    def cancel(self):
        self.is_cancelled = True


class Task:
    def __init__(self, period_ms, method, cancellation_token):
        self.period_ms = period_ms
        self.method = method
        self.cancellation_token = cancellation_token


    async def run(self, *args, **kwargs):
        while not self.cancellation_token.is_cancelled:
            await asyncio.sleep_ms(self.period_ms)

            await self.method(*args, **kwargs)


class TaskCoordinator:
    _tasks = None
    _cancellation_token = None

    def __init__(self):
        self._tasks = []
        self._cancellation_token = CancellationToken()


    def register_periodic_task(self, period_ms, method):
        self._tasks.append(Task(period_ms, method, self._cancellation_token))


    async def run_tasks(self):
        task_list = [task.run() for task in self._tasks]
        await asyncio.gather(*task_list)


    def cancel_tasks(self):
        self._cancellation_token.cancel()


# ================================
# ================================
# Application/Page Classes
# ================================
# ================================

class Page:
    _ui = None

    _battery_monitor = None

    def __init__(self, x, y, width, height):
        self._ui = UserInterface(x, y, width, height)
        self._task_coordinator = TaskCoordinator()


    def add_title_bar(self):
        # TODO: Use a single instance of BatteryMonitor
        self._ui.add_title_bar(BatteryMonitor())


    def _render(self):
        self.virtual_render(self._ui, self._ui.x, self._ui.y, self._ui.width, self._ui.height)


    def define_periodic_tasks(self):
        self._task_coordinator.register_periodic_task(2, self.touch_event_loop)

        if self._ui.title_bar:
            self._task_coordinator.register_periodic_task(100, self._ui.title_bar.battery_measurement_loop)
            self._task_coordinator.register_periodic_task(5000, self._ui.title_bar.battery_display_loop)
            self._task_coordinator.register_periodic_task(1000, self._ui.title_bar.update_time_indicator_loop)

        self.virtual_define_periodic_tasks(self._task_coordinator)


    # Abstract Methods

    def virtual_render(self, ui, x, y, screen_width, screen_height):
        raise NotImplementedError()

    def virtual_define_periodic_tasks(self, task_coordinator):
        raise NotImplementedError()


    # Periodic Tasks

    async def touch_event_loop(self):
        self._ui.trigger_touch_events()

        M5.update()


class PageManager:
    _pages = None

    def __init__(self):
        self._pages = {}


    def add_page(self, name, page):
        self._pages[name] = page


    async def switch_page(self, name):
        page = self._pages[name]

        M5.Display.startWrite()

        page._render()

        M5.Display.endWrite()

        page.define_periodic_tasks()
        await page._task_coordinator.run_tasks()
