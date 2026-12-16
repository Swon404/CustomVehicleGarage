# Custom Vehicle Garage for Mario Kart Wii

Create your own Mario Kart Wii vehicles and use them in Dolphin or on a Wii with Riivolution. You can also add community vehicle textures, character appearances, tracks and item appearances.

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

On launch, the app checks whether a previous import has the game files required
by this version. If files are missing, empty, or the vehicle data cannot be read,
it asks you to import fresh game data. **Import Now** uses your saved game image
and DolphinTool when they are available; otherwise **Open Setup** lets you select
them. You can cancel and import later. Saved garages and creations are kept.

### 2. Make a vehicle

1. In **My Garage**, choose **Create Vehicle**.
2. Pick the original kart or bike your creation will replace. The game has 36 vehicle slots; the app does not add extra slots.
3. The stock vehicle's name is filled in for you; change it if you like, adjust the stats and save. Hover over a stat for a description. You can enter exact values outside the slider range, but extreme values may behave unexpectedly.
4. Include the vehicle in your garage's build. Only one creation can be active for each stock slot.

You can keep separate setups using **Manage Garages**. Each garage remembers its vehicles and active track, character and item replacements; imported tracks, character packs and item packs, including their in-game names and track lap settings, are shared between garages. New garages start with stock tracks, characters and items, while duplicating a garage copies its selections. Existing garages retain their previous selections after upgrading. To try OnnY's 36 custom vehicles, select **OnnY's Custom Vehicles** on the Build & Install page; it uses the current garage's tracks, characters and items. Use **View Examples** and **Edit Garage Copy** to make your own editable copy.

### 3. Add community creations (optional)

- **Vehicle textures:** While editing a vehicle, browse or import a compatible SZS or ZIP, then save the vehicle. The pack's wiki title or filename suggests the vehicle name; you can keep an existing name instead.
- **Characters:** Open **My Characters**, select a stock character, browse or import a pack, and activate it. Replace an active pack when prompted, or select a character and choose **Restore Stock**. Its wiki title or filename becomes its in-game name; use **In-Game Name** to change it or leave it blank for the stock name. The browser's filter is based on the community wiki and can miss compatible packs. Turn it off to browse everything.
- **Tracks:** Open **My Tracks**, browse or import a track, select a stock slot on the left and a saved track on the right, then activate it. You can replace an active track when prompted, or select a slot and choose **Restore Stock**. The selection details show the saved track's in-game name, active slot and laps. The in-game name is filled from the wiki title or filename; select the saved track and use **In-Game Name** to change it or leave it blank for the stock name.

To change the number of laps for a saved track, select it and choose **Set Laps**.
Enter 1-9, or leave it blank for the normal three laps. Re-import your game data
on the Setup page if the build asks for it. Custom laps use a small Riivolution
patch and can conflict with other mods that change the game's lap-count code.

For browser downloads, open the creator's download page, save the file, return to the app and choose **Import Downloaded File**. The app confirms when the import finishes. A ZIP or RAR containing several tracks imports each main track separately and pairs its matching `_d` multiplayer file when available. If a character archive contains alternative versions, choose the folder you want; files directly in that folder and its parent folders are included.

SZS and ZIP files are supported. RAR files can be imported using Windows 11's built-in archive decoder when available; otherwise extract them first. Password-protected RAR files and other archive formats must be extracted first. Check each creator's terms before using or sharing their work.

The browsers use the [Custom Mario Kart Wiiki](https://mkwiiki.org/) for their catalogues and previews. Each wiki page identifies its creator and links to available downloads; the downloads may be hosted elsewhere.

To make your own creations, see [MKWii Advanced Editor](https://github.com/WiiListZ/mkwii-advanced-editor) for tracks, [RiiStudio](https://github.com/snailspeed3/RiiStudio) for 3D models and textures, and [MK Skin Studio](https://github.com/karps-games/mk-skin-studio) for character skins. These are separate tools, not included with this app; export compatible files before importing them here.

### Item appearances

**Item and shared-object appearances:** Open **My Items**, then **Browse Items**
to search all 36 shared-model categories, item packs and race-effect packs on the
Wiiki. Entries without download links remain visible and open their wiki page.
The item-type filter distinguishes dropped and in-use models where the game uses
separate files. For example, `item_killer.brres` is the dropped Bullet Bill;
`kart_killer.brres` is its in-use appearance.

Open the creator's download page, save the file, then choose **Import Downloaded
File**. Loose BRRES files, `RKRace.breff`/`RKRace.breft`, SZS archives and ZIP/RAR
packs are supported. Preserve the original subfile names. SZS imports extract
only recognised appearance files; vehicle stats, item odds, gameplay code,
menu icons, trophies and unrelated files are left out. If a pack contains
conflicting alternative versions, extract the version you want first.

Select a saved pack and choose **Activate**, then build again. Several packs can
be active in each garage when they replace different subfiles. Activating an
overlapping pack asks before deactivating conflicting packs. **Deactivate** switches off one saved pack; **Remove** removes an inactive pack from the shared library. **Restore Stock**
clears that garage's appearance selection. Imported packs are shared, and garage
duplication copies selections. Garage JSON exports do not include these packs or
selections. Lakitu's lap and final-lap signs also patch language-specific archives;
re-import game data on Setup if the build requests them. Community models,
animations and effects still need in-game compatibility testing.

### Item properties

Open **My Items → Item Properties** to edit the active garage's item-selection
weights and effect timers. Choose a mode and position/score band, then set weights
from 0–255 for the 19 inventory items. Edited columns are converted to the stock
total of 200, so five equally weighted items each receive 40 units (20%). Shares
use 0.5% steps, and every enabled item retains at least one unit. The displayed
shares are before the game's eligibility, cooldown and capacity checks. An active column needs a positive
total. Unused special-box columns remain unchanged; Bullet Bill cannot be enabled
in Battle because arenas can lack item routes.

The **Items On/Off** tab provides clickable item icons. Turning an item off sets
its weight to zero across every position in the selected table. Each switch
recalculates that table's probabilities using the stock balance between the items
left on at each position. If none normally appear at a position, it uses their
pooled stock weights across the table instead. Turning an item back on uses its
stock profile, rather than its previous custom weights. Only the last item in the
whole table is protected from being turned off. Other tables and timers keep
their settings. You can fine-tune the probabilities with the sliders afterward.
Save, then rebuild to apply the switches. Unused special-box columns are preserved;
these shares remain subject to the game's eligibility, cooldown and capacity checks.

The **Apply to** dropdown initially defaults to **All modes and players**, switching items
across human, CPU, online, special-box and battle tables at once. Each table uses
its own stock balance. If switching an item off empties a table, that table uses
the other enabled items' pooled stock balance across all modes, even when they
have no stock chance in that table. Bullet Bill remains excluded from Battle.
**MIXED** means an item is on in some supported tables and off in others; clicking
it turns it on wherever supported. A switch is rejected for every table only
when a table would have no supported item left, with the affected mode named.
Selecting this option alone does not change probabilities.

**Equal probability for enabled items** is initially checked on the selection screen to share
the chance equally between the items switched on in each selected table, at
every position. Five items get 20% each; other counts may differ by 0.5% due to
integer rounding. Off items stay at zero and Bullet Bill stays excluded from
Battle. The checkbox follows **Apply to** and is remembered per table in the
garage, including when you change the item selection later. **Save** remembers
both the dropdown and the equal-probability choice for that garage, including
turning it off; reopening the app restores those choices. **Cancel** discards
unsaved changes. Untick it to restore
stock balancing for the enabled items. Editing a probability slider manually
turns equal balancing off for that table. Game eligibility checks still apply.

The icons are the original Mario Kart Wii artwork loaded from your imported
game. Existing setups load the race UI archive automatically when you open Item
Properties, using the game image and DolphinTool selected on Setup. New imports
include it. If the original image has moved, update its path on Setup first.

For race tables, choose a position and then **All positions** to use its current
weights as the starting point. Slider and numeric edits then apply to all 12
positions in that table when you save. Other tables keep their own settings.
**Restore All Positions** restores each position's own stock weights.

The timer tab controls Mushroom boost length, the Golden Mushroom usable window,
Star duration and Mega Mushroom duration, in whole frames (60 frames per second).
Timers currently require the verified original US `RMCE01` game revision; other
regions and modified modules are rejected for timer edits. Probability editing
does not require that timer revision. Existing original game data stays unchanged.

If an older build froze after changing the Golden Mushroom timer, rebuild with
the current app. A corrected file-patch alignment preserves the game instruction
containing that timer; both short and long overrides were affected in older builds.

Choose **Save**, then build again. Rules are independent of appearance packs and
are copied when duplicating a garage. **Restore This Column**, **Restore Stock
Timers** and **Restore All Stock** reset the corresponding overrides after saving
and rebuilding. Garage JSON transfers currently contain vehicle settings only,
so they do not transfer item rules. Modified gameplay still needs in-game testing;
online rules require matching setups and compatibility checks.

### 4. Build and play

1. Open **Build & Install** and choose your garage or OnnY's collection.
2. Choose **Build & Play in Dolphin**, or select an output folder and choose **Build & Install Mod**. For a Wii, select the SD card and use Riivolution.
3. If starting Dolphin manually, right-click the game, choose **Start with Riivolution Patches...**, and enable Custom Vehicle Garage.

Active character and item appearances and, when enabled, active tracks are included with the selected vehicles. Saving a creation alone does not install it: build again to apply changes. Building replaces the previous Custom Vehicle Garage mod at the selected destination. **Cancel Build** keeps the previous installation if used before final installation starts.

## Important limitations

- Community packs may cover only some vehicles, characters or multiplayer modes. Missing variants remain unchanged. The app checks filenames and archive structure, but cannot guarantee a pack works in-game.
- Character imports replace race appearances, not menu portraits or sounds. A character pack may also change a vehicle model. If a character and vehicle texture replace the same file, the build stops and asks you to deactivate one.
- Track images and music remain unchanged. If a track has no `_d` file, the main track is used for split-screen after confirmation, but may not work correctly.
- Custom lap counts are experimental. One and four laps were tested in Dolphin VS mode on the US game; other counts, regions, modes and Wii consoles need testing. Nine laps may display as eight on the in-game counter. Tracks without a lap override use three laps.
- Character and track names are shortened automatically to fit the smallest menu slot across all imported language files; saved names remain unchanged. The build reports shortened names. Vehicle names can optionally be shortened.
- Updated stat bars, community character and texture replacements, track names and some region-specific behaviour still need more in-game testing. There is no live 3D preview or texture menu-icon replacement.

## Saving, sharing and updating

On Windows, your creations and imported game data are stored under `%APPDATA%\CustomVehicleGarage`. Updating the app does not remove them. Garage exports contain vehicle stats and texture references only, **not** track, character or item selections, game files or texture archives; re-import missing textures on another PC. To remove an imported track, character or item pack, first deactivate it in every garage using it.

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

The lap patch is based on [MKWii Advanced Editor](https://github.com/WiiListZ/mkwii-advanced-editor) by WiiListZ ([MIT licence](vehiclegarage/assets/licenses/WiiListZ-MIT.txt)). The [Lap & Speed Modifier](https://mkwiiki.org/wiki/Lap_%26_Speed_Modifier) by MrBean35000vr, Geeh and MrEvil also documents the track lap field; it is not included.

Mario Kart Wii is a Nintendo game. This project is not affiliated with Nintendo.
