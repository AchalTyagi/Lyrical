"""Windows system controls: volume, brightness, Wi-Fi, Bluetooth, mute.

Controls use the project's Qt, pycaw/comtypes, and PowerShell APIs.
"""

import ctypes
import ctypes.wintypes as wintypes
import os
import subprocess
import uuid

from core.logging_config import get_logger

logger = get_logger(__name__)


class _Guid(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _WlanInterfaceInfo(ctypes.Structure):
    _fields_ = [
        ("InterfaceGuid", _Guid),
        ("Description", wintypes.WCHAR * 256),
        ("State", wintypes.DWORD),
    ]


class _WlanInterfaceInfoList(ctypes.Structure):
    _fields_ = [
        ("NumberOfItems", wintypes.DWORD),
        ("Index", wintypes.DWORD),
        ("Interfaces", _WlanInterfaceInfo * 1),
    ]


class _Dot11Ssid(ctypes.Structure):
    _fields_ = [
        ("uSSIDLength", wintypes.ULONG),
        ("ucSSID", ctypes.c_ubyte * 32),
    ]


class _WlanAssociationAttributes(ctypes.Structure):
    _fields_ = [
        ("dot11Ssid", _Dot11Ssid),
        ("dot11BssType", wintypes.DWORD),
        ("dot11Bssid", ctypes.c_ubyte * 6),
        ("dot11PhyType", wintypes.DWORD),
        ("uDot11PhyIndex", wintypes.DWORD),
        ("wlanSignalQuality", wintypes.DWORD),
        ("ulRxRate", wintypes.DWORD),
        ("ulTxRate", wintypes.DWORD),
    ]


class _WlanSecurityAttributes(ctypes.Structure):
    _fields_ = [
        ("bSecurityEnabled", wintypes.BOOL),
        ("bOneXEnabled", wintypes.BOOL),
        ("dot11AuthAlgorithm", wintypes.DWORD),
        ("dot11CipherAlgorithm", wintypes.DWORD),
    ]


class _WlanConnectionAttributes(ctypes.Structure):
    _fields_ = [
        ("isState", wintypes.DWORD),
        ("wlanConnectionMode", wintypes.DWORD),
        ("strProfileName", wintypes.WCHAR * 256),
        ("wlanAssociationAttributes", _WlanAssociationAttributes),
        ("wlanSecurityAttributes", _WlanSecurityAttributes),
    ]


class _WlanPhyRadioState(ctypes.Structure):
    _fields_ = [
        ("PhyIndex", wintypes.DWORD),
        ("SoftwareState", wintypes.DWORD),
        ("HardwareState", wintypes.DWORD),
    ]


class _WlanRadioState(ctypes.Structure):
    _fields_ = [
        ("NumberOfPhys", wintypes.DWORD),
        ("PhyStates", _WlanPhyRadioState * 1),
    ]


class _SystemPowerStatus(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


_DEVICE_NOTIFY_CALLBACK = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(
    wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p
)


class _DeviceNotifySubscribeParameters(ctypes.Structure):
    _fields_ = [
        ("Callback", _DEVICE_NOTIFY_CALLBACK),
        ("Context", ctypes.c_void_p),
    ]


_ENERGY_SAVER_GUID_BYTES = uuid.UUID(
    "550e8400-e29b-41d4-a716-446655440000"
).bytes_le
_ENERGY_SAVER_GUID = _Guid.from_buffer_copy(_ENERGY_SAVER_GUID_BYTES)
_PBT_POWERSETTINGCHANGE = 0x8013
_DEVICE_NOTIFY_CALLBACK_FLAG = 2
_energy_saver_status = None
_energy_saver_monitor_attempted = False
_energy_saver_callback = None
_energy_saver_subscription = None
_energy_saver_notification_handle = None
_energy_saver_power_library = None


def _handle_energy_saver_notification(context, event_type, setting):
    global _energy_saver_status
    if event_type != _PBT_POWERSETTINGCHANGE or not setting:
        return 0

    address = ctypes.cast(setting, ctypes.c_void_p).value
    if address is None:
        return 0
    header = ctypes.string_at(address, 20)
    if header[:16] != _ENERGY_SAVER_GUID_BYTES:
        return 0

    data_length = int.from_bytes(header[16:20], "little")
    if data_length < ctypes.sizeof(wintypes.DWORD):
        return 0
    value = int.from_bytes(
        ctypes.string_at(address + 20, ctypes.sizeof(wintypes.DWORD)),
        "little",
    )
    if value in (0, 1, 2):
        _energy_saver_status = value != 0
    return 0


def _watch_energy_saver():
    global _energy_saver_monitor_attempted
    global _energy_saver_callback, _energy_saver_subscription
    global _energy_saver_notification_handle, _energy_saver_power_library
    if _energy_saver_monitor_attempted:
        return
    _energy_saver_monitor_attempted = True

    try:
        _energy_saver_power_library = ctypes.WinDLL(
            "PowrProf", use_last_error=True
        )
    except OSError:
        logger.exception("Energy Saver notifications are unavailable")
        return

    register = getattr(
        _energy_saver_power_library,
        "PowerSettingRegisterNotification",
        None,
    )
    if register is None:
        logger.error("PowerSettingRegisterNotification is unavailable")
        return
    register.argtypes = [
        ctypes.POINTER(_Guid),
        wintypes.DWORD,
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    register.restype = wintypes.DWORD

    _energy_saver_callback = _DEVICE_NOTIFY_CALLBACK(
        _handle_energy_saver_notification
    )
    _energy_saver_subscription = _DeviceNotifySubscribeParameters(
        _energy_saver_callback, None
    )
    handle = wintypes.HANDLE()
    result = register(
        ctypes.byref(_ENERGY_SAVER_GUID),
        _DEVICE_NOTIFY_CALLBACK_FLAG,
        ctypes.cast(
            ctypes.pointer(_energy_saver_subscription), wintypes.HANDLE
        ),
        ctypes.byref(handle),
    )
    if result != 0:
        logger.error(
            "Energy Saver notification registration failed with code %s",
            result,
        )
        return
    _energy_saver_notification_handle = handle


def _hidden_process_options():
    """Return subprocess options that suppress Windows console windows."""
    if os.name != "nt":
        return {}

    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {
        "creationflags": subprocess.CREATE_NO_WINDOW,
        "startupinfo": startupinfo,
    }


def _run_ps(cmd):
    """Run PowerShell silently and return stdout without blocking the UI."""
    try:
        out = subprocess.check_output(
            [
                "powershell.exe",
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-Command",
                cmd,
            ],
            stderr=subprocess.STDOUT,
            timeout=8,
            **_hidden_process_options(),
        )
        return out.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        logger.debug("PowerShell command failed", exc_info=True)
        return ""


def _wifi_radio_state(toggle=False):
    """Query or toggle the Wi-Fi software-radio state through WLAN API."""
    wlanapi = ctypes.WinDLL("wlanapi.dll")
    wlanapi.WlanOpenHandle.argtypes = [
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.HANDLE),
    ]
    wlanapi.WlanEnumInterfaces.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.POINTER(_WlanInterfaceInfoList)),
    ]
    wlanapi.WlanQueryInterface.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_Guid),
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.DWORD),
    ]
    wlanapi.WlanSetInterface.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_Guid),
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    wlanapi.WlanFreeMemory.argtypes = [ctypes.c_void_p]
    wlanapi.WlanCloseHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]

    negotiated_version = wintypes.DWORD()
    client = wintypes.HANDLE()
    result = wlanapi.WlanOpenHandle(
        2, None, ctypes.byref(negotiated_version), ctypes.byref(client)
    )
    if result != 0:
        return None

    interface_list = ctypes.POINTER(_WlanInterfaceInfoList)()
    radio_data = ctypes.c_void_p()
    try:
        result = wlanapi.WlanEnumInterfaces(
            client, None, ctypes.byref(interface_list)
        )
        if result != 0 or not interface_list:
            return None

        interface_count = interface_list.contents.NumberOfItems
        if not interface_count:
            return None
        entries_address = (
            ctypes.addressof(interface_list.contents)
            + _WlanInterfaceInfoList.Interfaces.offset
        )
        interfaces = ctypes.cast(
            entries_address,
            ctypes.POINTER(_WlanInterfaceInfo * interface_count),
        ).contents
        interface = interfaces[0]

        data_size = wintypes.DWORD()
        value_type = wintypes.DWORD()
        result = wlanapi.WlanQueryInterface(
            client,
            ctypes.byref(interface.InterfaceGuid),
            4,
            None,
            ctypes.byref(data_size),
            ctypes.byref(radio_data),
            ctypes.byref(value_type),
        )
        if result != 0 or not radio_data:
            return None

        radio_state = ctypes.cast(
            radio_data, ctypes.POINTER(_WlanRadioState)
        ).contents
        phy_count = radio_state.NumberOfPhys
        if not phy_count:
            return None
        phy_address = (
            radio_data.value + _WlanRadioState.PhyStates.offset
        )
        phy_states = ctypes.cast(
            phy_address,
            ctypes.POINTER(_WlanPhyRadioState * phy_count),
        ).contents

        radio_on = any(
            phy.SoftwareState == 1 and phy.HardwareState == 1
            for phy in phy_states
        )
        if not toggle:
            return radio_on

        next_software_state = 2 if radio_on else 1
        for index in range(phy_count):
            phy_states[index].SoftwareState = next_software_state
            result = wlanapi.WlanSetInterface(
                client,
                ctypes.byref(interface.InterfaceGuid),
                4,
                ctypes.sizeof(_WlanPhyRadioState),
                ctypes.byref(
                    phy_states,
                    index * ctypes.sizeof(_WlanPhyRadioState),
                ),
                None,
            )
            if result != 0:
                return None
        return not radio_on
    finally:
        if radio_data:
            wlanapi.WlanFreeMemory(radio_data)
        if interface_list:
            wlanapi.WlanFreeMemory(interface_list)
        wlanapi.WlanCloseHandle(client, None)



def _endpoint_volume():
    """Return pycaw's endpoint volume interface across supported API versions."""
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    device = AudioUtilities.GetSpeakers()
    endpoint = getattr(device, "EndpointVolume", None)
    if endpoint is not None:
        return endpoint

    interface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return interface.QueryInterface(IAudioEndpointVolume)


def get_volume():
    """Return master volume as 0-100 int, or None. Uses pycaw, not PowerShell."""
    try:
        volume = _endpoint_volume()
        return round(volume.GetMasterVolumeLevelScalar() * 100)
    except Exception:
        logger.debug("Could not read master volume", exc_info=True)
        return None


def set_volume(percent):
    """Set master volume to 0-100 using pycaw without spawning a process."""
    try:
        value = max(0, min(100, int(percent)))
        _endpoint_volume().SetMasterVolumeLevelScalar(value / 100.0, None)
        return True
    except Exception:
        logger.exception("Could not set master volume")
        return False


def get_brightness():
    """Return screen brightness as 0-100 int, or None."""
    out = _run_ps("(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness")
    if out:
        try:
            return int(out.split()[0])
        except ValueError:
            pass
    return None


def set_brightness(percent):
    """Set screen brightness to 0-100. Call from a worker thread."""
    value = max(0, min(100, int(percent)))
    result = _run_ps(
        f"$br = Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods; "
        f"if ($null -eq $br) {{ throw 'Brightness control is unavailable' }}; "
        f"$result = $br.WmiSetBrightness(1, {value}); "
        f"if ($result.ReturnValue -ne 0) {{ throw 'WmiSetBrightness failed' }}; "
        f"'OK'"
    )
    return result == "OK"


def get_battery_status():
    """Return battery percentage, charging, saver, and time-to-full status."""
    _watch_energy_saver()
    get_power_status = ctypes.WinDLL("Kernel32").GetSystemPowerStatus
    get_power_status.argtypes = [ctypes.POINTER(_SystemPowerStatus)]
    get_power_status.restype = wintypes.BOOL

    status = _SystemPowerStatus()
    if not get_power_status(ctypes.byref(status)):
        return None

    percent = (
        None if status.BatteryLifePercent == 255
        else int(status.BatteryLifePercent)
    )
    battery_flag = int(status.BatteryFlag)
    charging = (
        None
        if battery_flag == 255
        else bool(battery_flag & 8)
    )
    full_time = int(status.BatteryFullLifeTime)
    seconds_to_full = (
        full_time
        if charging is True and 0 < full_time < 0xFFFFFFFF
        else None
    )

    return {
        "available": battery_flag != 128,
        "percent": percent,
        "charging": charging,
        "energy_saver": (
            bool(status.SystemStatusFlag) or _energy_saver_status is True
        ),
        "ac_online": (
            None if status.ACLineStatus == 255
            else status.ACLineStatus == 1
        ),
        "seconds_to_full": seconds_to_full,
    }



_bluetooth_device = None


def _get_bluetooth_device():
    """Return one persistent Qt handle for the local Bluetooth radio."""
    global _bluetooth_device
    if _bluetooth_device is None:
        from PySide6.QtBluetooth import QBluetoothLocalDevice

        _bluetooth_device = QBluetoothLocalDevice()
    return _bluetooth_device


def toggle_bluetooth():
    """Toggle the local Bluetooth radio without launching a PowerShell process."""
    from PySide6.QtBluetooth import QBluetoothLocalDevice

    device = _get_bluetooth_device()
    if not device.isValid():
        return False

    next_mode = (
        QBluetoothLocalDevice.HostMode.HostConnectable
        if device.hostMode() == QBluetoothLocalDevice.HostMode.HostPoweredOff
        else QBluetoothLocalDevice.HostMode.HostPoweredOff
    )
    device.setHostMode(next_mode)
    return True


def get_bluetooth_state():
    """Return Bluetooth adapter state (True/False/None)."""
    from PySide6.QtBluetooth import QBluetoothLocalDevice

    device = _get_bluetooth_device()
    if not device.isValid():
        return None
    return device.hostMode() != QBluetoothLocalDevice.HostMode.HostPoweredOff



def get_mute():
    """Return True if master audio is muted, False if unmuted, None if unknown."""
    try:
        return bool(_endpoint_volume().GetMute())
    except Exception:
        return None


def set_mute(mute):
    """Mute or unmute master audio without launching PowerShell."""
    try:
        _endpoint_volume().SetMute(bool(mute), None)
        return True
    except Exception:
        logger.exception("Could not change mute state")
        return False



def toggle_wifi():
    """Toggle Wi-Fi without requiring elevated adapter-management rights."""
    return _wifi_radio_state(toggle=True) is not None


def get_wifi_state():
    """Return True if Wi-Fi radio is on, False if off, None if unavailable."""
    return _wifi_radio_state()


def get_wifi_connection_name():
    """Return the connected Wi-Fi SSID through the native Windows WLAN API.

    Using the WLAN API avoids parsing localized ``netsh`` output, which can
    otherwise leave the Control Center showing only the generic "On" state.
    """
    if not hasattr(ctypes, "WinDLL"):
        return None

    wlanapi = ctypes.WinDLL("wlanapi.dll")
    wlanapi.WlanOpenHandle.argtypes = [
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.HANDLE),
    ]
    wlanapi.WlanEnumInterfaces.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.POINTER(_WlanInterfaceInfoList)),
    ]
    wlanapi.WlanQueryInterface.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_Guid),
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.DWORD),
    ]
    wlanapi.WlanFreeMemory.argtypes = [ctypes.c_void_p]
    wlanapi.WlanCloseHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]

    negotiated_version = wintypes.DWORD()
    client = wintypes.HANDLE()
    result = wlanapi.WlanOpenHandle(
        2, None, ctypes.byref(negotiated_version), ctypes.byref(client)
    )
    if result != 0:
        return None

    interface_list = ctypes.POINTER(_WlanInterfaceInfoList)()
    try:
        result = wlanapi.WlanEnumInterfaces(
            client, None, ctypes.byref(interface_list)
        )
        if result != 0 or not interface_list:
            return None

        interface_count = interface_list.contents.NumberOfItems
        if not interface_count:
            return None

        entries_address = (
            ctypes.addressof(interface_list.contents)
            + _WlanInterfaceInfoList.Interfaces.offset
        )
        interfaces = ctypes.cast(
            entries_address,
            ctypes.POINTER(_WlanInterfaceInfo * interface_count),
        ).contents

        # WLAN_INTF_OPCODE_CURRENT_CONNECTION = 7.
        for interface in interfaces:
            data_size = wintypes.DWORD()
            value_type = wintypes.DWORD()
            connection_data = ctypes.c_void_p()
            result = wlanapi.WlanQueryInterface(
                client,
                ctypes.byref(interface.InterfaceGuid),
                7,
                None,
                ctypes.byref(data_size),
                ctypes.byref(connection_data),
                ctypes.byref(value_type),
            )
            try:
                if result != 0 or not connection_data:
                    continue

                connection = ctypes.cast(
                    connection_data,
                    ctypes.POINTER(_WlanConnectionAttributes),
                ).contents
                # wlan_interface_state_connected = 1.
                if connection.isState != 1:
                    continue

                ssid = connection.wlanAssociationAttributes.dot11Ssid
                length = min(int(ssid.uSSIDLength), 32)
                if not length:
                    continue

                name = bytes(ssid.ucSSID[:length]).decode(
                    "utf-8", errors="replace"
                ).strip()
                if name:
                    return name
            finally:
                if connection_data:
                    wlanapi.WlanFreeMemory(connection_data)

        return None
    finally:
        if interface_list:
            wlanapi.WlanFreeMemory(interface_list)
        wlanapi.WlanCloseHandle(client, None)


def get_wifi_network_details():
    """Return details for the currently connected Wi-Fi network."""
    details = {
        "network": "Not connected",
        "ssid": "Not connected",
        "status": "Disconnected",
        "signal": "N/A",
        "protocol": "N/A",
        "channel": "N/A",
        "security": "N/A",
        "ip": "N/A",
        "gateway": "N/A",
        "dns": "N/A",
        "speed": "N/A",
    }

    interfaces = _run_ps(
        "$output = netsh wlan show interfaces; "
        "$output -join \"`n\""
    )
    if interfaces:
        fields = {
            "ssid": "SSID",
            "status": "State",
            "signal": "Signal",
            "protocol": "Radio type",
            "channel": "Channel",
            "security": "Authentication",
            "speed": "Receive rate",
        }
        for key, label in fields.items():
            for line in interfaces.splitlines():
                if ":" in line:
                    name, value = line.split(":", 1)
                    if name.strip().lower().startswith(label.lower()):
                        details[key] = (
                            f"{value.strip()} Mbps"
                            if key == "speed" and value.strip()
                            else value.strip()
                        )
                        break
        details["network"] = details["ssid"]

        if details["status"].lower() != "connected":
            details["status"] = "Disconnected"

    # The native WLAN API is language-independent; use it as the authoritative
    # SSID/status source even when Windows has localized netsh field labels.
    connected_ssid = get_wifi_connection_name()
    if connected_ssid:
        details["ssid"] = connected_ssid
        details["network"] = connected_ssid
        details["status"] = "Connected"

    network = _run_ps(
        "$net = Get-NetIPConfiguration -Detailed | Where-Object { "
        "$_.NetAdapter.Status -eq 'Up' -and "
        "(($_.InterfaceAlias -match 'Wi-Fi|Wireless|WLAN') -or "
        "(Get-NetAdapter -Name $_.InterfaceAlias -ErrorAction SilentlyContinue).NdisPhysicalMedium -eq 9) "
        "} | Select-Object -First 1; "
        "if ($net) { "
        "$ip = @($net.IPv4Address | Select-Object -First 1).IPAddress; "
        "$gateway = @($net.IPv4DefaultGateway | Select-Object -First 1).NextHop; "
        "$dns = @($net.DNSServer.ServerAddresses | Where-Object { $_ -match '^\\d{1,3}(\\.|$)' }) -join ', '; "
        "[PSCustomObject]@{ip=$ip; gateway=$gateway; dns=$dns} | ConvertTo-Json -Compress "
        "} "
    )
    if network:
        try:
            import json
            addresses = json.loads(network)
            if addresses.get("ip"):
                details["ip"] = str(addresses["ip"])
            if addresses.get("gateway"):
                details["gateway"] = str(addresses["gateway"])
            if addresses.get("dns"):
                details["dns"] = str(addresses["dns"])
        except Exception:
            logger.exception("Could not parse Wi-Fi network address details")

    if details["ip"] == "N/A" or details["gateway"] == "N/A" or details["dns"] == "N/A":
        ipconfig = _run_ps("ipconfig /all")
        if ipconfig:
            in_wifi = False
            dns_lines = []
            for line in ipconfig.splitlines():
                stripped = line.strip()
                lower = stripped.lower()
                if lower.startswith("wireless lan adapter") or lower.startswith("wireless adapter"):
                    in_wifi = True
                    continue
                if stripped and not line.startswith((" ", "\t")):
                    in_wifi = False
                if not in_wifi:
                    continue

                if ":" in stripped:
                    name, value = stripped.split(":", 1)
                    name = name.strip().lower()
                    value = value.strip()
                    if "ipv4 address" in name and details["ip"] == "N/A":
                        details["ip"] = value.replace("(Preferred)", "").strip()
                    elif "default gateway" in name and details["gateway"] == "N/A":
                        details["gateway"] = value
                    elif "dns servers" in name:
                        dns_lines.append(value)
                    elif dns_lines and name == "":
                        dns_lines.append(value)
                    elif dns_lines and not any(marker in name for marker in (
                        "description", "physical address", "dhcp enabled",
                        "autoconfiguration", "ipv6",
                    )) and value:
                        dns_lines.append(value)
            if dns_lines and details["dns"] == "N/A":
                details["dns"] = ", ".join(
                    value for value in dns_lines if value
                )

    if details["status"].lower() == "connected" and details["ssid"] == "Not connected":
        details["ssid"] = "Connected network"
        details["network"] = "Connected network"
    return details
