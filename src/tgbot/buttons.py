import random

INLINE_KEYBOARD_BUTTON_STYLES = ("primary", "success", "danger")


def select_random_inline_keyboard_button_style() -> str:
    return random.choices(INLINE_KEYBOARD_BUTTON_STYLES, k=1)[0]
