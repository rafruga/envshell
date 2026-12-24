# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
import subprocess
from typing import List, Dict
from loguru import logger
import re


"""
Thanks to @kaipark for the following code.
"""

def get_wifi_status() -> bool:
    """Get WiFi power status

    Returns:
        bool: True if WiFi is enabled, False otherwise
    """
    try:
        result = subprocess.run(
            ["nmcli", "radio", "wifi"], capture_output=True, text=True
        )
        return result.stdout.strip().lower() == "enabled"
    except Exception as e:
        logger.error(f"Failed getting WiFi status: {e}")
        return False


def set_wifi_power(enabled: bool) -> None:
    """Set WiFi power state

    Args:
        enabled (bool): True to enable, False to disable
    """
    try:
        state = "on" if enabled else "off"
        subprocess.run(["nmcli", "radio", "wifi", state], check=True)
    except subprocess.CalledProcessError as e:
        logger.error(f"Failed setting WiFi power: {e}")


def get_wifi_networks() -> List[Dict[str, str]]:
    """Get list of available WiFi networks

    Returns:
        List[Dict[str, str]]: List of network dictionaries
    """
    try:
        # Check if WiFi is supported on this system
        result = subprocess.run(
            ["nmcli", "-t", "-f", "DEVICE,TYPE", "device"],
            capture_output=True,
            text=True,
        )
        wifi_interfaces = [line for line in result.stdout.split("\n") if "wifi" in line]
        if not wifi_interfaces:
            logger.warning("WiFi is not supported on this machine")
            return []

        # Use --terse mode and specific fields for more reliable parsing
        result = subprocess.run(
            [
                "nmcli",
                "-t",
                "-f",
                "IN-USE,SSID,SIGNAL,SECURITY",
                "device",
                "wifi",
                "list",
            ],
            capture_output=True,
            text=True,
        )
        output = result.stdout
        networks = []
        for line in output.split("\n"):
            if not line.strip():
                continue
            # Split by ':' since we're using terse mode
            parts = line.split(":")
            if len(parts) >= 4:
                in_use = "*" in parts[0]
                ssid = parts[1]
                signal = parts[2] if parts[2].strip() else "0"
                security = parts[3] if parts[3].strip() != "" else "none"
                # Only add networks with valid SSIDs
                if ssid and ssid.strip():
                    networks.append(
                        {
                            "in_use": in_use,
                            "ssid": ssid.strip(),
                            "signal": signal.strip(),
                            "security": security.strip(),
                        }
                    )
        networks = sorted(
            networks, key=lambda network: ((not network["in_use"]), network["ssid"])
        )
        return networks
    except Exception as e:
        logger.error(f"Failed getting WiFi networks: {e}")
        return []


def get_connection_info(ssid: str) -> Dict[str, str]:
    """Get information about a WiFi connection

    Args:
        ssid (str): Network SSID

    Returns:
        Dict[str, str]: Dictionary containing connection information
    """
    try:
        result = subprocess.run(
            ["nmcli", "-t", "connection", "show", ssid], capture_output=True, text=True
        )
        output = result.stdout
        info = {}
        for line in output.split("\n"):
            if ":" in line:
                key, value = line.split(":", 1)
                info[key.strip()] = value.strip()
        return info
    except Exception as e:
        logger.error(f"Failed getting connection info: {e}")
        return {}


def connect_network(ssid: str, password: str = "", remember: bool = True) -> bool:
    """Connect to a WiFi network

    Args:
        ssid (str): Network SSID
        password (str, optional): Network password. Defaults to None.
        remember (bool, optional): Whether to save the connection. Defaults to True.

    Returns:
        bool: True if connection successful, False otherwise
    """
    try:
        # First try to connect using saved connection
        try:
            subprocess.run(["nmcli", "con", "up", ssid], check=True)
            return True
        except subprocess.CalledProcessError:
            # If saved connection fails, try with password if provided
            if password:
                cmd = ["nmcli", "device", "wifi", "connect", ssid, "password", password]
                if not remember:
                    cmd.extend(["--temporary"])
                subprocess.run(cmd, check=True)
                return True
            return False
    except subprocess.CalledProcessError as e:
        logger.error(f"Failed connecting to network: {e}")
        return False


def disconnect_network(ssid: str) -> bool:
    """Disconnect from a WiFi network

    Args:
        ssid (str): Network SSID

    Returns:
        bool: True if disconnection successful, False otherwise
    """
    try:
        subprocess.run(["nmcli", "connection", "down", ssid], check=True)
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"Failed disconnecting from network: {e}")
        return False


def forget_network(ssid: str) -> bool:
    """Remove a saved WiFi network

    Args:
        ssid (str): Network SSID

    Returns:
        bool: True if removal successful, False otherwise
    """
    try:
        subprocess.run(["nmcli", "connection", "delete", ssid], check=True)
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"Failed removing network: {e}")
        return False

import json
from pathlib import Path


def get_active_interface():
    for family, destination in (
        ("-4", "1.1.1.1"),
        ("-6", "2606:4700:4700::1111"),
    ):
        try:
            result = subprocess.run(
                ["ip", "-j", family, "route", "get", destination],
                capture_output=True,
                text=True,
                timeout=2,
                check=True,
            )
            routes = json.loads(result.stdout)
            for route in routes:
                interface = route.get("dev")
                if interface and interface != "lo":
                    return interface
        except (OSError, ValueError, subprocess.SubprocessError):
            continue

    return None


def get_network_speed():
    interface = get_active_interface()

    if interface:
        try:
            path = Path("/sys/class/net") / interface / "statistics"
            return {
                "interface": interface,
                "rx_bytes": int((path / "rx_bytes").read_text()),
                "tx_bytes": int((path / "tx_bytes").read_text()),
                "wifi_supported": True,
            }
        except (OSError, ValueError):
            pass

    return {
        "interface": None,
        "rx_bytes": 0,
        "tx_bytes": 0,
        "wifi_supported": False,
    }


def remove_ansi(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def fetch_currently_connected_ssid():
    interface = get_active_interface()

    if not interface:
        return None

    try:
        result = subprocess.run(
            ["nmcli", "--escape", "no", "-g",
             "GENERAL.TYPE,GENERAL.CONNECTION",
             "device", "show", interface],
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )

        values = result.stdout.splitlines()

        if values and values[0] == "ethernet":
            return "Ethernet"

        if len(values) > 1 and values[1] not in ("", "--"):
            return values[1]

    except (OSError, subprocess.SubprocessError):
        pass

    return interface
