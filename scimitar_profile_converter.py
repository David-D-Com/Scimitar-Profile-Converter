import argparse
import copy
from pathlib import Path
import re
import sys
import uuid
import xml.etree.ElementTree as ET


SOURCE_ID = "Scimitar PRO RGB"
TARGET_ID = "SCIMITAR RGB ELITE SS"
ICUE_ELITE_ACTION_ID = "Scimitar RGB Elite"


def dynamic_children(parent):
    if parent is None:
        return []
    return [child for child in list(parent) if re.fullmatch(r"value\d+", child.tag)]


def next_value_tag(parent):
    indexes = []
    for child in dynamic_children(parent):
        try:
            indexes.append(int(child.tag[5:]))
        except ValueError:
            pass
    return f"value{max(indexes, default=-1) + 1}"


def direct_key_text(entry):
    key = entry.find("./key")
    if key is not None and len(key) == 0:
        return key.text
    return None


def nested_key_text(entry, name):
    node = entry.find(f"./key/{name}")
    return node.text if node is not None else None


def entry_identity(entry):
    return (
        direct_key_text(entry)
        or nested_key_text(entry, "modelId")
        or nested_key_text(entry, "identifier")
    )


def find_profile_properties(root, group_key):
    for entry in root.findall(".//properties/*"):
        if direct_key_text(entry) == group_key:
            return entry.find("./value/properties")
    return None


def find_proxy_properties(root, group_key, proxy_name):
    group_props = find_profile_properties(root, group_key)
    if group_props is None:
        return None

    for prop in dynamic_children(group_props):
        if prop.findtext("./polymorphic_name") == proxy_name:
            return prop.find("./ptr_wrapper/data/properties")
    return None


def find_map_entry(parent, key_text):
    for entry in dynamic_children(parent):
        if entry_identity(entry) == key_text:
            return entry
    return None


def replace_or_append_direct_entry(parent, new_entry, target_key):
    existing = find_map_entry(parent, target_key)
    if existing is not None:
        index = list(parent).index(existing)
        new_entry.tag = existing.tag
        parent.remove(existing)
        parent.insert(index, new_entry)
        return "replaced"

    new_entry.tag = next_value_tag(parent)
    parent.append(new_entry)
    return "added"


def remove_map_entries(parent, key_texts):
    removed = 0
    for entry in list(dynamic_children(parent)):
        if entry_identity(entry) in key_texts:
            parent.remove(entry)
            removed += 1
    return removed


def max_numeric_id(root):
    max_id = 2147483647
    for node in root.iter("id"):
        if node.text and node.text.isdigit():
            max_id = max(max_id, int(node.text))
    return max_id


def freshen_numeric_ids(element, next_id):
    for node in element.iter("id"):
        if node.text and node.text.isdigit():
            next_id += 1
            node.text = str(next_id)
    return next_id


def replace_direct_child(parent, tag, replacement):
    existing = parent.find(tag)
    replacement = copy.deepcopy(replacement)
    if existing is not None:
        index = list(parent).index(existing)
        parent.remove(existing)
        parent.insert(index, replacement)
    else:
        parent.append(replacement)


def clone_actions(root, source_id, target_id):
    actions_props = find_proxy_properties(root, "Mouse", "ActionsProperty::Proxy")
    if actions_props is None:
        raise ValueError("No Mouse ActionsProperty block found")

    source_entry = find_map_entry(actions_props, source_id)
    if source_entry is None:
        raise ValueError(f"No source action block named {source_id!r} found")

    icue_elite_entry = find_map_entry(actions_props, ICUE_ELITE_ACTION_ID)
    action_source = icue_elite_entry if icue_elite_entry is not None else source_entry

    new_entry = copy.deepcopy(action_source)
    new_entry.find("./key").text = target_id
    result = replace_or_append_direct_entry(actions_props, new_entry, target_id)
    removed = remove_map_entries(actions_props, (ICUE_ELITE_ACTION_ID,))
    action_count = len(new_entry.findall(".//actions/*"))
    source_label = ICUE_ELITE_ACTION_ID if icue_elite_entry is not None else source_id

    return {
        "result": result,
        "removed": removed,
        "actions": action_count,
        "source": source_label,
    }


def dpi_mode_id(dpi_mode_entry):
    node = dpi_mode_entry.find("./value/ptr_wrapper/data/id")
    return node.text if node is not None else None


def set_dpi_mode_id(dpi_mode_entry, mode_id):
    node = dpi_mode_entry.find("./value/ptr_wrapper/data/id")
    if node is not None:
        node.text = mode_id


def set_dpi_property_id(dpi_property_entry, mode_id):
    node = dpi_property_entry.find("./value/ptr_wrapper/data/id")
    if node is not None:
        node.text = mode_id


def copy_dpi_payload(source_mode, target_mode):
    source_data = source_mode.find("./value/ptr_wrapper/data")
    target_data = target_mode.find("./value/ptr_wrapper/data")
    if source_data is None or target_data is None:
        return 0

    copied = 0
    for tag in ("name", "active", "defaultIndex", "defaultModeIndex", "isDefault"):
        source_child = source_data.find(tag)
        if source_child is not None:
            replace_direct_child(target_data, tag, source_child)
            copied += 1

    source_settings = source_data.find("settings")
    target_settings = target_data.find("settings")
    if source_settings is None:
        return copied

    if target_settings is None:
        replace_direct_child(target_data, "settings", source_settings)
        return copied + len(dynamic_children(source_settings))

    for source_setting in dynamic_children(source_settings):
        setting_key = direct_key_text(source_setting)
        target_setting = find_map_entry(target_settings, setting_key)
        if target_setting is None:
            new_setting = copy.deepcopy(source_setting)
            new_setting.tag = next_value_tag(target_settings)
            target_settings.append(new_setting)
            copied += 1
            continue

        source_value_data = source_setting.find("./value/ptr_wrapper/data")
        target_value_data = target_setting.find("./value/ptr_wrapper/data")
        if source_value_data is None or target_value_data is None:
            continue

        for tag in ("enabled", "independent", "dpiX", "dpiY", "color"):
            source_child = source_value_data.find(tag)
            if source_child is not None:
                replace_direct_child(target_value_data, tag, source_child)
        copied += 1

    return copied


def clone_dpi_entry(source_entry, target_id, mode_id, next_id):
    new_entry = copy.deepcopy(source_entry)
    key = new_entry.find("./key")
    if key is not None and len(key) == 0:
        key.text = target_id
    else:
        model_id = new_entry.find("./key/modelId")
        if model_id is not None:
            model_id.text = target_id

    set_dpi_mode_id(new_entry, mode_id)
    set_dpi_property_id(new_entry, mode_id)
    next_id = freshen_numeric_ids(new_entry, next_id)
    return new_entry, next_id


def sync_dpi(root, source_id, target_id):
    dpi_modes = root.find(".//dpiModes")
    dpi_props = find_proxy_properties(root, "Mouse", "DPIProperty::Proxy")
    if dpi_modes is None or dpi_props is None:
        return {"mode": "missing", "settings": 0}

    source_mode = find_map_entry(dpi_modes, source_id)
    source_prop = find_map_entry(dpi_props, source_id)
    if source_mode is None or source_prop is None:
        return {"mode": "missing-source", "settings": 0}

    target_mode = find_map_entry(dpi_modes, target_id)
    target_prop = find_map_entry(dpi_props, target_id)
    next_id = max_numeric_id(root)

    if target_mode is None:
        mode_id = "{" + str(uuid.uuid4()) + "}"
        target_mode, next_id = clone_dpi_entry(source_mode, target_id, mode_id, next_id)
        target_mode.tag = next_value_tag(dpi_modes)
        dpi_modes.append(target_mode)
        mode_result = "added"
    else:
        mode_id = dpi_mode_id(target_mode)
        mode_result = "updated"

    if target_prop is None:
        if mode_id is None:
            mode_id = "{" + str(uuid.uuid4()) + "}"
            set_dpi_mode_id(target_mode, mode_id)
        target_prop, next_id = clone_dpi_entry(source_prop, target_id, mode_id, next_id)
        target_prop.tag = next_value_tag(dpi_props)
        dpi_props.append(target_prop)
    elif mode_id is not None:
        set_dpi_property_id(target_prop, mode_id)

    settings_copied = copy_dpi_payload(source_mode, target_mode)
    return {"mode": mode_result, "settings": settings_copied}


def copy_explicit_lighting_maps(root, source_id, target_id):
    copied = 0
    proxy_names = {
        "AdvancedLightingsProperty::Proxy",
        "BasicLightingsProperty::Proxy",
        "AggregatedLightingsProperty::Proxy",
    }

    for group_key in ("Mouse",):
        group_props = find_profile_properties(root, group_key)
        if group_props is None:
            continue
        for prop in dynamic_children(group_props):
            if prop.findtext("./polymorphic_name") not in proxy_names:
                continue
            prop_map = prop.find("./ptr_wrapper/data/properties")
            source_entry = find_map_entry(prop_map, source_id)
            if prop_map is None or source_entry is None or find_map_entry(prop_map, target_id) is not None:
                continue
            new_entry = copy.deepcopy(source_entry)
            key = new_entry.find("./key")
            if key is not None and len(key) == 0:
                key.text = target_id
            model_id = new_entry.find("./key/modelId")
            if model_id is not None and len(model_id) == 0:
                model_id.text = target_id
            new_entry.tag = next_value_tag(prop_map)
            prop_map.append(new_entry)
            copied += 1

    return copied


def convert_file(input_path, output_path, source_id=SOURCE_ID, target_id=TARGET_ID,
                 include_dpi=True, include_lighting=False):
    tree = ET.parse(input_path)
    root = tree.getroot()

    action_stats = clone_actions(root, source_id, target_id)
    dpi_stats = sync_dpi(root, source_id, target_id) if include_dpi else {"mode": "skipped", "settings": 0}
    lighting_entries = copy_explicit_lighting_maps(root, source_id, target_id) if include_lighting else 0

    ET.indent(tree, space="\t")
    tree.write(output_path, encoding="utf-8", xml_declaration=True)

    return {
        "actions": action_stats,
        "dpi": dpi_stats,
        "lighting_entries": lighting_entries,
    }


def default_output_path(input_path, output_dir=None, suffix=" Elite"):
    input_path = Path(input_path)
    output_dir = Path(output_dir) if output_dir else input_path.parent
    return output_dir / f"{input_path.stem}{suffix}{input_path.suffix}"


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description=(
            "Convert Scimitar PRO RGB iCUE profile actions and DPI to "
            "Scimitar RGB Elite entries."
        )
    )
    parser.add_argument("profiles", nargs="*", help=".cueprofile files to convert")
    parser.add_argument("-o", "--output", help="Output file. Only valid with one input profile.")
    parser.add_argument("--output-dir", help="Directory for converted files")
    parser.add_argument("--suffix", default=" Elite", help="Output filename suffix before extension")
    parser.add_argument("--source-id", default=SOURCE_ID, help="Source device id")
    parser.add_argument("--target-id", default=TARGET_ID, help="Target Elite device id")
    parser.add_argument("--no-dpi", action="store_true", help="Do not copy DPI settings")
    parser.add_argument(
        "--include-lighting",
        action="store_true",
        help="Copy explicitly device-keyed mouse lighting maps if the profile contains any",
    )
    return parser.parse_args(argv)


def cli(argv):
    args = parse_args(argv)
    if not args.profiles:
        return gui()

    if args.output and len(args.profiles) != 1:
        raise SystemExit("--output can only be used with a single input profile")

    for profile in args.profiles:
        output = Path(args.output) if args.output else default_output_path(
            profile, args.output_dir, args.suffix
        )
        stats = convert_file(
            profile,
            output,
            source_id=args.source_id,
            target_id=args.target_id,
            include_dpi=not args.no_dpi,
            include_lighting=args.include_lighting,
        )
        print(
            f"[OK] {profile} -> {output} | "
            f"actions {stats['actions']['result']} from {stats['actions']['source']!r} "
            f"({stats['actions']['actions']} assignments); "
            f"dpi {stats['dpi']['mode']} ({stats['dpi']['settings']} settings copied); "
            f"lighting entries copied {stats['lighting_entries']}"
        )


def gui():
    from tkinter import END, Listbox
    from tkinterdnd2 import DND_FILES, TkinterDnD

    root = TkinterDnD.Tk()
    root.title("CUE Profile Converter")
    root.geometry("560x320")

    file_list = Listbox(root, width=90, height=16)
    file_list.pack(padx=10, pady=10)

    def drop_event(event):
        files = root.tk.splitlist(event.data)
        for filename in files:
            if filename.lower().endswith((".cueprofile", ".xml")):
                file_list.insert(END, filename)
                output = default_output_path(filename)
                try:
                    stats = convert_file(filename, output)
                    print(
                        f"[OK] Created {output}: "
                        f"{stats['actions']['actions']} Elite assignments, "
                        f"DPI {stats['dpi']['mode']}"
                    )
                except Exception as exc:
                    print(f"[ERROR] {filename}: {exc}")
            else:
                print(f"[SKIP] Not a .cueprofile file: {filename}")

    file_list.drop_target_register(DND_FILES)
    file_list.dnd_bind("<<Drop>>", drop_event)

    print("Drag and drop .cueprofile files into the window to convert them.")
    root.mainloop()


if __name__ == "__main__":
    cli(sys.argv[1:])
