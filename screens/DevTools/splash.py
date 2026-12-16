"""Install the PiHome boot splash and quiet the boot console (Pi only).

Moved unchanged from the old Dev Tools screen; runs off the main thread and
returns a message for the user.
"""

import subprocess

from util.phlog import PIHOME_LOGGER


def install_splash():
    PIHOME_LOGGER.info("DevTools: Installing boot splash...")
    pihome_dir = "/usr/local/PiHome"
    errors = []

    # 1. Install fbi
    try:
        subprocess.run(
            ["sudo", "apt-get", "-y", "install", "fbi"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
        )
    except Exception as e:
        errors.append("fbi install: {}".format(e))

    # 2. Install splash service
    try:
        subprocess.run(
            ["sudo", "cp",
             "{}/setup/pihome-splash.service".format(pihome_dir),
             "/etc/systemd/system/"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
        )
        subprocess.run(
            ["sudo", "systemctl", "daemon-reload"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
        )
        subprocess.run(
            ["sudo", "systemctl", "enable", "pihome-splash.service"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
        )
    except Exception as e:
        errors.append("splash service: {}".format(e))

    # 3. Update PiHome service (adds splash kill before start)
    try:
        subprocess.run(
            ["sudo", "cp",
             "{}/setup/pihome.service".format(pihome_dir),
             "/etc/systemd/system/"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
        )
        subprocess.run(
            ["sudo", "systemctl", "daemon-reload"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
        )
    except Exception as e:
        errors.append("pihome service: {}".format(e))

    # 4. Quiet boot console
    try:
        cmdline = "/boot/cmdline.txt"
        import os
        if not os.path.isfile(cmdline) and os.path.isfile("/boot/firmware/cmdline.txt"):
            cmdline = "/boot/firmware/cmdline.txt"

        if os.path.isfile(cmdline):
            with open(cmdline, "r") as f:
                current = f.read().strip()

            quiet_opts = ["quiet", "splash", "loglevel=0", "logo.nologo",
                          "vt.global_cursor_default=0", "consoleblank=0"]
            for opt in quiet_opts:
                if opt not in current:
                    current += " " + opt

            subprocess.run(
                ["sudo", "bash", "-c",
                 "cp {0} {0}.bak && echo '{1}' > {0}".format(cmdline, current)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
            )
    except Exception as e:
        errors.append("cmdline.txt: {}".format(e))

    # 5. Disable rainbow splash
    try:
        config = "/boot/config.txt"
        import os
        if not os.path.isfile(config) and os.path.isfile("/boot/firmware/config.txt"):
            config = "/boot/firmware/config.txt"

        if os.path.isfile(config):
            with open(config, "r") as f:
                contents = f.read()
            if "disable_splash=1" not in contents:
                subprocess.run(
                    ["sudo", "bash", "-c",
                     "echo 'disable_splash=1' >> {}".format(config)],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
                )
    except Exception as e:
        errors.append("config.txt: {}".format(e))

    if errors:
        msg = "Completed with errors:\n" + "\n".join(errors)
        PIHOME_LOGGER.error("DevTools: Splash install errors: {}".format(errors))
    else:
        msg = "Boot splash installed. Reboot to see it."
        PIHOME_LOGGER.info("DevTools: Boot splash installed successfully")

    return msg
