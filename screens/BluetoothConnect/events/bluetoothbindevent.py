from events.pihomeevent import PihomeEvent
from screens.BluetoothConnect.services.ble_service import BLE_SERVICE


class BluetoothBindEvent(PihomeEvent):
    """Bind a command token from a BLE device to a PiHome event.

    When the device sends that token, the nested event fires. Re-sending the
    same command (and device) replaces the binding. Bindings persist across
    restarts in cache/bluetooth_bindings.json.

    Any "$1" in the nested event is replaced with the value the device sent, so
    binding "dial" to {"type": "brightness", "level": "$1"} lets a physical knob
    send "dial:80".
    """

    type = "bluetooth_bind"

    def __init__(self, command=None, event=None, device=None, description=None, **kwargs):
        super().__init__()
        self.command = command
        self.event = event
        self.device = device
        self.description = description

    def execute(self):
        return BLE_SERVICE.bind(self.command, self.event,
                                device=self.device, description=self.description)

    def to_definition(self):
        snapshot = BLE_SERVICE.get_snapshot()
        return {
            "type": self.type,
            "command": self._command_field(snapshot),
            "device": self._device_field(snapshot),
            "event": self.type_def("event", True, "The PiHome event to fire when the token arrives"),
            "description": self.type_def("string", False, "Optional note shown on the Bluetooth screen",
                                         hidden=True),
        }

    def _command_field(self, snapshot):
        """Tokens devices have sent (newest first), as choices; typed text before any."""
        tokens = []
        for entry in snapshot.get("recent") or []:
            command = str(entry.get("command") or "").strip()
            if command and command not in tokens:
                tokens.append(command)
        if not tokens:
            return self.type_def("string", True, "The token the device sends, e.g. button_a",
                                 label="Button")
        return self.type_def("option", True, "The token the device sends",
                             {t: t for t in tokens[:24]}, label="Button")

    def _device_field(self, snapshot):
        devices = snapshot.get("devices") or []
        if not devices:
            return self.type_def("string", False, "Restrict this binding to one device address. Omit to accept the token from any paired device",
                                 hidden=True)
        options = {"": "Any device"}
        options.update({d["address"]: d.get("name") or d["address"] for d in devices})
        return self.type_def("option", False, "Restrict this binding to one device, or accept the token from any",
                             options, label="From")
