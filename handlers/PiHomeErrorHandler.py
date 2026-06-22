import traceback

from kivy.base import ExceptionManager, ExceptionHandler

from util.phlog import PIHOME_LOGGER


class PiHomeErrorHandler(ExceptionHandler):
    def handle_exception(self, inst):
        try:
            tb = "".join(traceback.format_exception(
                type(inst), inst, inst.__traceback__))
        except Exception:
            tb = str(inst)
        print(tb)
        try:
            PIHOME_LOGGER.error("An error occurred: " + str(inst) + "\n" + tb)
        except Exception:
            pass
        return ExceptionManager.PASS

