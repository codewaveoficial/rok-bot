"""Compat: BlueStacks API agora aponta para LDPlayer."""
from __future__ import annotations

from src.adb.ldplayer import (
    BlueStacksInstance,
    EmulatorInstance,
    InstanceProbe,
    adb_path_from_config,
    ensure_display_matches_adb,
    instance_serial,
    launch_instance,
    list_instances_via_console,
    open_multi_instance_manager,
    parse_bluestacks_conf,
    parse_emulator_instances,
    parse_ldplayer_vms,
    probe_all_instances,
    probe_instance,
    reboot_instance,
    set_resolution,
)

__all__ = [
    "BlueStacksInstance",
    "EmulatorInstance",
    "InstanceProbe",
    "adb_path_from_config",
    "ensure_display_matches_adb",
    "instance_serial",
    "launch_instance",
    "list_instances_via_console",
    "open_multi_instance_manager",
    "parse_bluestacks_conf",
    "parse_emulator_instances",
    "parse_ldplayer_vms",
    "probe_all_instances",
    "probe_instance",
    "reboot_instance",
    "set_resolution",
]
