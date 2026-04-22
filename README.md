# Scimitar Profile Converter

Small Python utility for converting Corsair iCUE profile entries from a
**Scimitar PRO RGB** mouse to a **Scimitar RGB Elite** mouse.

The main goal is to make key assignments from old Scimitar PRO RGB profiles
show up for the Scimitar RGB Elite, despite iCUE using different internal
device identifiers for very similar hardware.

## Important Warning

This is not thoroughly tested. It was built from a small set of real iCUE 5
profiles and some trial-and-error import testing.

Before using it:

- Back up your original `.cueprofile` files.
- Export a fresh copy of anything important from iCUE first.
- Test converted profiles one at a time.
- Expect that your mileage may vary across iCUE versions and profile contents.

If iCUE refuses to import a converted file, do not overwrite your original.

## What It Converts

The converter currently:

- Copies or remaps Scimitar PRO RGB action assignments to the Scimitar RGB Elite
  hardware id used by iCUE.
- Copies DPI settings from the Pro entry to the Elite entry while preserving
  existing Elite/iCUE scaffolding when possible.
- Optionally attempts to copy explicitly device-keyed mouse lighting maps with
  `--include-lighting`.

Lighting support is intentionally conservative. Many iCUE lighting entries are
keyed by capabilities rather than by the mouse model name, so there may be
nothing explicit to copy.

## Usage

Run with Python 3:

```powershell
python scimitar_profile_converter.py "My Profile.cueprofile"
```

By default, this writes a sibling file with ` Elite` added before the extension:

```text
My Profile Elite.cueprofile
```

Convert multiple profiles:

```powershell
python scimitar_profile_converter.py "Blender.cueprofile" "VS Code.cueprofile"
```

Choose an output file:

```powershell
python scimitar_profile_converter.py "Default Profile.cueprofile" --output "Default Profile Elite.cueprofile"
```

Include the conservative lighting attempt:

```powershell
python scimitar_profile_converter.py "Default Profile.cueprofile" --include-lighting
```

Skip DPI conversion:

```powershell
python scimitar_profile_converter.py "Default Profile.cueprofile" --no-dpi
```

## Notes

The known source and target device ids are:

```text
Source: Scimitar PRO RGB
Target: SCIMITAR RGB ELITE SS
```

Some profiles may also contain an iCUE-created action block named
`Scimitar RGB Elite`. When present, the converter prefers using that block as
the action source because it appears to preserve iCUE's own Elite-side
serialization better than cloning the Pro action block directly.

## Privacy

This repository intentionally ignores `.cueprofile` and `.cuefolder` files.
iCUE profiles may contain personal application paths, macro data, and device
configuration details.

## License

MIT. See [LICENSE](LICENSE).
