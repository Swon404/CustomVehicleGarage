"""Entry point: `python -m vehiclegarage` opens the app; `build` makes the mod without a window."""

import argparse
import sys
from pathlib import Path

from vehiclegarage import characters, disc, export, items, presets, tracks
from vehiclegarage.garages import Garages
from vehiclegarage.garage_library import GarageCharacters, GarageTracks
from vehiclegarage.settings import Settings, cache_dir, data_dir, texture_dir


def build(args: argparse.Namespace) -> int:
    root = Path(args.data) if args.data else data_dir()
    settings = Settings.load(root)
    if args.disc:
        tool = Path(args.dolphintool or settings.dolphintool or disc.find_dolphintool() or "")
        settings.game_id = disc.import_game(tool, Path(args.disc), cache_dir(root))
        settings.save(root)
    if not settings.game_id:
        print("error: import a game first with --disc", file=sys.stderr)
        return 1
    garages = Garages(root)
    creations = garages.library().all()
    if garages.fit_names():
        active = [creation for creation in creations if creation.enabled]
        creations, shortened = presets.fit_names(active, cache_dir(root) / settings.game_id, settings.game_id, lambda: None)
        if shortened:
            print("Shortened vehicle names: " + ", ".join(shortened))
    track_library = GarageTracks(tracks.Library(root), garages, garages.active_id)
    saved_tracks = track_library.all() if settings.include_tracks else []
    track_files = track_library.outputs(saved_tracks) if settings.include_tracks else None
    character_library = GarageCharacters(characters.Library(root), garages, garages.active_id)
    saved_characters = character_library.all()
    def report(message: str, _fraction: float) -> None:
        if message.startswith("Shortened character names: "):
            print(message)

    out = export.build_mod(cache_dir(root) / settings.game_id, settings.game_id, creations, Path(args.out), progress=report,
                           texture_dir=texture_dir(root), track_files=track_files,
                           track_names=tracks.active_game_names(saved_tracks),
                           character_files=character_library.outputs(saved_characters),
                           laps_enabled=tracks.needs_lap_patch(saved_tracks),
                           character_names=characters.active_game_names(saved_characters),
                           item_models=items.Library(root).selected_models(garages),
                           item_rules=garages.item_rules())
    print(f"wrote mod to {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vehiclegarage")
    parser.add_argument("--data", help="data folder (default: %%APPDATA%%\\CustomVehicleGarage)")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("gui", help="open the garage app (default)")
    b = sub.add_parser("build", help="build the mod from saved creations without opening the app")
    b.add_argument("--out", required=True, help="SD card root or Dolphin Load/Riivolution folder")
    b.add_argument("--disc", help="import this game image first")
    b.add_argument("--dolphintool", help="path to DolphinTool.exe")
    b.set_defaults(func=build)

    args = parser.parse_args(argv)
    if args.command == "build":
        try:
            return args.func(args)
        except (ValueError, RuntimeError, OSError) as err:
            print(f"error: {err}", file=sys.stderr)
            return 1
    from vehiclegarage import app

    app.main(Path(args.data) if args.data else None)
    return 0
