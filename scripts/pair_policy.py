"""G3 paired-build policy shared by the OTA collector and coordinator.

Only changes to cross-component contracts require a joint build. Ordinary
renderer, weather, UI, and device-local changes remain independently releasable.
Missing impact evidence is treated conservatively as joint.
"""
from fnmatch import fnmatchcase

ESP32_TO_MCU_PATTERNS = (
    "screen-source.lock.json",
    "screen-release.lock.json",
    "BRY88BBA15G/protocol/**",
    "BRY88BBA15G/screen-protocol.lock.json",
    "BRY88BBA15G/screen_ota.inc",
    "BRY88BBA15G/screen_update_start.inc",
    "BRY88BBA15G/screen_commands.inc",
    "BRY88BBA15G/screen_media.inc",
    "BRY88BBA15G/screen_uart_handoff.h",
    "BRY88BBA15G/screen_services.inc",
    "BRY88BBA15G/screen_module.inc",
    "BRY88BBA15G/screen_relay.inc",
    "BRY88BBA15G/screen_startup.inc",
    "BRY88BBA15G/screen_guard.inc",
    "BRY88BBA15G/screen_diagnostics.inc",
    "BRY88BBA15G/screen_calibration.inc",
    "BRY88BBA15G/screen_settings_snapshot.h",
    "BRY88BBA15G/screen_page.inc",
    "BRY88BBA15G/screen_brightness.inc",
    "BRY88BBA15G/screen_appearance.inc",
    "BRY88BBA15G/layout_upload.h",
    "BRY88BBA15G/online_ota.inc",
)

MCU_TO_ESP32_PATTERNS = (
    "protocol/**",
    "include/ota.h",
    "include/maintenance.h",
    "include/stream.h",
    "include/media.h",
    "include/media_source.h",
    "include/album_mode.h",
    "include/screen.h",
    "include/update.h",
    "include/sensor_rx.h",
    "include/services.h",
    "src/ota.c",
    "src/maintenance.c",
    "src/stream.c",
    "src/media.c",
    "src/media_source.c",
    "src/album_mode.c",
    "src/module_control.c",
    "src/sensor_rx.c",
    "src/services.c",
)


def requires_peer(meta, component):
    """Return True when this build must be paired with a rebuilt peer."""
    if component not in ("esp32", "mcu"):
        raise ValueError("component must be 'esp32' or 'mcu'")
    if not isinstance(meta, dict):
        return True
    paths = meta.get("changed_paths")
    if meta.get("impact_unknown") is True or not isinstance(paths, list):
        return True
    if any(not isinstance(path, str) or not path for path in paths):
        return True
    patterns = ESP32_TO_MCU_PATTERNS if component == "esp32" else MCU_TO_ESP32_PATTERNS
    return any(fnmatchcase(path, pattern) for path in paths for pattern in patterns)


def exact_pair_required(esp_meta, mcu_meta):
    """Whether both artifacts must come from the same locked MCU source commit."""
    return requires_peer(esp_meta, "esp32") or requires_peer(mcu_meta, "mcu")


def pair_is_compatible(esp_meta, mcu_meta):
    """Independent updates may ship alone; joint updates must satisfy the MCU lock."""
    if not exact_pair_required(esp_meta, mcu_meta):
        return True
    lock = esp_meta.get("screen_lock") if isinstance(esp_meta, dict) else None
    return isinstance(lock, dict) and lock.get("commit") == mcu_meta.get("commit")


def _trusted_independent_update(esp_meta, mcu_meta, trusted_pair):
    """Allow one independently changed component beside the already-published peer."""
    if not isinstance(trusted_pair, dict):
        return False
    if (esp_meta.get("commit") == trusted_pair.get("esp32_commit")
            and not requires_peer(mcu_meta, "mcu")):
        return True
    if (mcu_meta.get("commit") == trusted_pair.get("mcu_commit")
            and not requires_peer(esp_meta, "esp32")):
        return True
    return False


def pair_is_joint(esp_meta, mcu_meta, trusted_pair=None):
    if _trusted_independent_update(esp_meta, mcu_meta, trusted_pair):
        return False
    return exact_pair_required(esp_meta, mcu_meta)


def safe_pair_is_compatible(esp_meta, mcu_meta, trusted_pair=None):
    if _trusted_independent_update(esp_meta, mcu_meta, trusted_pair):
        return True
    return pair_is_compatible(esp_meta, mcu_meta)
