# Custom Vehicle Garage for Mario Kart Wii

Create your own Mario Kart Wii vehicles and use them in Dolphin or on a Wii with Riivolution. You can also add community vehicle textures, character appearances and tracks.

[Download the latest Windows app](https://github.com/Swon404/CustomVehicleGarage/releases/latest/download/CustomVehicleGarage.exe)

## About us

Custom Vehicle Garage began with an idea and design by OnnY, age 9. He and his dad, Swon404, built it together with help from AI. OnnY is testing it and coming up with ideas for what to add next.

Swon404 has been a software engineer for more than 30 years. "I haven't typed code by hand for nearly two years now, I miss it, but AI is changing how software gets made and it's here the stay."

To all the software engineers whose work was basically stolen to make today's AI tools: thank you!!

## User guide

### 1. Set up your game

1. Download and run the Windows app.
2. Open **Setup**, select your own Mario Kart Wii disc image and Dolphin's `DolphinTool.exe`, and choose **Import Game Data**. `DolphinTool.exe` comes with Dolphin.
3. Wait for the import to finish. Game files are not included with this app.

US, European, Japanese and Korean game regions are supported. Korean users should re-import game data if they used an older version of the app.

### 2. Make a vehicle

1. In **My Garage**, choose **Create Vehicle**.
2. Pick the original kart or bike your creation will replace. The game has 36 vehicle slots; the app does not add extra slots.
3. Give it a name, adjust the stats and save it. Hover over a stat for a description. You can enter exact values outside the slider range, but extreme values may behave unexpectedly.
4. Include the vehicle in your garage's build. Only one creation can be active for each stock slot.

You can keep separate collections using **Manage Garages**. To try OnnY's 36 custom vehicles, select **OnnY's Custom Vehicles** on the Build & Install page. Use **View Examples** and **Edit Garage Copy** to make your own editable copy.

### 3. Add community creations (optional)

- **Vehicle textures:** While editing a vehicle, browse or import a compatible SZS or ZIP, then save the vehicle.
- **Characters:** Open **My Characters**, select a stock character, browse or import a pack, and activate it. The browser's filter is based on the community wiki and can miss compatible packs. Turn it off to browse everything.
- **Tracks:** Open **My Tracks**, browse or import a track, select a stock course and activate it. You can optionally set an in-game name for the slot.

For browser downloads, open the creator's download page, save the file, return to the app and choose **Import Downloaded File**. The app confirms when the import finishes. A ZIP containing several tracks imports each main track separately and pairs its matching `_d` multiplayer file when available. If a character ZIP contains alternative versions, choose the folder you want; files directly in that folder and its parent folders are included.

SZS and ZIP files are supported. Extract RAR and other archive formats first. Check each creator's terms before using or sharing their work.

### 4. Build and play

1. Open **Build & Install** and choose your garage or OnnY's collection.
2. Choose **Build & Play in Dolphin**, or select an output folder and choose **Build & Install Mod**. For a Wii, select the SD card and use Riivolution.
3. If starting Dolphin manually, right-click the game, choose **Start with Riivolution Patches...**, and enable Custom Vehicle Garage.

Active characters and, when enabled, active tracks are included with the selected vehicles. Saving a creation alone does not install it: build again to apply changes. Building replaces the previous Custom Vehicle Garage mod at the selected destination. **Cancel Build** keeps the previous installation if used before final installation starts.

## Important limitations

- Community packs may cover only some vehicles, characters or multiplayer modes. Missing variants remain unchanged. The app checks filenames and archive structure, but cannot guarantee a pack works in-game.
- Character imports replace race appearances, not menu portraits or sounds. A character pack may also change a vehicle model. If a character and vehicle texture replace the same file, the build stops and asks you to deactivate one.
- Track images and music remain unchanged. If a track has no `_d` file, the main track is used for split-screen after confirmation, but may not work correctly.
- Custom lap counts are not supported. The [Lap & Speed Modifier](https://mkwiiki.org/wiki/Lap_%26_Speed_Modifier), developed by MrBean35000vr with help from Geeh and MrEvil, provides background; this app does not include it.
- Long vehicle or track names may not fit the game's existing text space. The build reports this; vehicle names can optionally be shortened.
- Updated stat bars, community character and texture replacements, track names and some region-specific behaviour still need more in-game testing. There is no live 3D preview or texture menu-icon replacement.

## Saving, sharing and updating

On Windows, your creations and imported game data are stored under `%APPDATA%\CustomVehicleGarage`. Updating the app does not remove them. Garage exports contain stats and texture references, **not** game files or texture archives; re-import missing textures on another PC.

The app remembers the size and position of its windows and input prompts. If a monitor is disconnected, it moves saved windows back onto an available screen. File pickers and message boxes are controlled by your operating system.

Official releases can offer **Update to Latest** in the app. If an older version cannot update, download the latest executable from the link above. Development builds do not offer automatic updates.

## For developers

The app uses Python's standard library and DolphinTool; game data is never bundled. From the project folder:

```powershell
python -m unittest discover -s tests -t . -v
.\build_exe.ps1
```

Run `python -m vehiclegarage` to open the app from source. To build without the window:

```powershell
python -m vehiclegarage build --out "D:\sd" --disc "game.rvz" --dolphintool "C:\Dolphin\DolphinTool.exe"
```

The command-line build uses the selected garage and its saved settings. GitHub Actions tests and builds pushes to `main`, and publishes successful current builds as releases.

## Credits

Created by **Swon404 and OnnY**. Thanks to the [Dolphin](https://dolphin-emu.org/) team, the [Custom Mario Kart Wiiki](https://mkwiiki.org/) community and the individual creators of community content. Their work belongs to them. The executable includes Python and other runtime components with their own [licence notices](https://docs.python.org/3/license.html).

Mario Kart Wii is a Nintendo game. This project is not affiliated with Nintendo.
