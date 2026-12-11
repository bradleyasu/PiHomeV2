from theme.color import Color
from util.configuration import Configuration
from util.const import CONF_FILE, THEME_FILE
from util.tools import hex
import os as _os
from kivy.clock import Clock
from kivy.core.text import LabelBase

_FONT_DIR = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 'fonts')

class Theme():
    ''' ENUM VALUES, KEY, DEFAULT_LIGHT, SECTION'''
    COLOR_PRIMARY             = ['primary', Color.GRAY_100, Color.DARK_GRAY_100, 'colors']
    COLOR_SECONDARY           = ['secondary', Color.GRAY_200, Color.DARK_GRAY_75, 'colors']

    BACKGROUND_PRIMARY        = ['primary',Color.GRAY_100, Color.DARK_GRAY_100,  'backgrounds']
    BACKGROUND_SECONDARY      = ['secondary', Color.GRAY_200, Color.DARK_GRAY_75, 'backgrounds']
    BACKGROUND_SURFACE        = ['surface', Color.SURFACE, Color.DARK_SURFACE, 'backgrounds']
    BACKGROUND_BORDER         = ['border', Color.BORDER, Color.DARK_BORDER, 'backgrounds']

    # Dedicated warm accent (decoupled from semantic ALERT_INFO)
    ACCENT_PRIMARY            = ['primary', Color.CLAY_400, Color.DARK_CLAY_400, 'accent']

    TEXT_PRIMARY              = ['primary', Color.GRAY_900, Color.DARK_GRAY_900, 'text']
    TEXT_SECONDARY            = ['secondary', Color.GRAY_700, Color.DARK_GRAY_800, 'text']
    TEXT_DANGER               = ['danger', Color.RED_400, Color.DARK_RED_400, 'text']
    TEXT_SUCCESS              = ['success', Color.GREEN_400, Color.DARK_GREEN_400, 'text']


    BUTTON_PRIMARY            = ['primary', Color.CLAY_400, Color.DARK_CLAY_400, 'buttons']
    BUTTON_SECONDARY          = ['secondary', Color.GRAY_200, Color.DARK_GRAY_50, 'buttons']
    BUTTON_DANGER             = ['danger', Color.RED_400, Color.DARK_RED_400, 'buttons']
    BUTTON_SUCCESS            = ['success', Color.GREEN_400, Color.DARK_GREEN_400, 'buttons']

    SWITCH_ACTIVE             = ['active', Color.CLAY_400, Color.DARK_CLAY_400, 'switch']
    SWITCH_INACTIVE             = ['inactive', Color.GRAY_400, Color.DARK_GRAY_400, 'switch']

    BUTTON_PRIMARY_ACCENT     = ['primary_accent', Color.CLAY_500, Color.DARK_GRAY_100, 'buttons']
    BUTTON_SECONDARY_ACCENT   = ['secondary_accent', Color.CLAY_400, Color.DARK_CLAY_400, 'buttons']

    BUTTON_PRIMARY_TEXT       = ['primary_accent', Color.GRAY_50, Color.DARK_GRAY_100, 'buttons']
    BUTTON_SECONDARY_TEXT     = ['secondary_accent', Color.CLAY_400, Color.DARK_CLAY_400, 'buttons']

    ALERT_DANGER              = ['danger', Color.RED_400, Color.DARK_RED_400, 'alerts']
    ALERT_WARNING             = ['warning', Color.ORANGE_400, Color.DARK_ORANGE_400,'alerts']
    ALERT_INFO                = ['info', Color.BLUE_400, Color.DARK_BLUE_400,'alerts']
    ALERT_SUCCESS             = ['success', Color.GREEN_400, Color.DARK_GREEN_400,'alerts']

    def __init__(self, **kwargs):
        super(Theme, self).__init__(**kwargs)
        self.load();
    
    def load(self):
        self.theme  = Configuration(THEME_FILE)
        self.mode = Configuration(CONF_FILE).get_int('theme', 'dark_mode', 0)
        LabelBase.register(name='Nunito',        fn_regular=_os.path.join(_FONT_DIR, 'Nunito-Regular.ttf'))
        # Real weights for display type (the clock, chip keys). Separate names so
        # existing `bold: True` labels keep their metrics. Nunito is OFL-licensed:
        # theme/fonts/Nunito-OFL.txt.
        LabelBase.register(name='NunitoSemiBold',  fn_regular=_os.path.join(_FONT_DIR, 'Nunito-SemiBold.ttf'))
        LabelBase.register(name='NunitoExtraBold', fn_regular=_os.path.join(_FONT_DIR, 'Nunito-ExtraBold.ttf'))
        LabelBase.register(name='ArialUnicode',   fn_regular=_os.path.join(_FONT_DIR, 'arial-unicode-ms.ttf'))
        LabelBase.register(name='MaterialIcons',  fn_regular=_os.path.join(_FONT_DIR, 'MaterialIcons-Regular.ttf'))

    def get_color(self, color, opacity = 1):
        if (self.mode == 0):
            key = color[0] + '_light'
            default = color[1]
        else:
            key = color[0] + '_dark'
            default = color[2]
        return hex(str(self.theme.get(color[3], key, default)), opacity)

    def hextorgb(self, color, opacity = 1):
        return hex(str(color), opacity)

THEME = Theme()