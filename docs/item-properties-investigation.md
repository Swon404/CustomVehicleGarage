# Mario Kart Wii item properties: feasibility and implementation investigation

Investigated 14 December 2026 against the current Custom Vehicle Garage source and the locally imported US game (`RMCE01`).

Implementation update: the initial per-garage probability and four-timer editor is
now implemented; see [the user instructions](../README.md#item-properties).
Timer patches require the investigated original US revision. The feasibility and
gameplay-validation limits below remain relevant to later stages.

15 December 2026 correction: timer file patches must start on four-byte
boundaries. Dolphin's [Riivolution file patcher](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/DiscIO/RiivolutionPatcher.cpp#L354)
discards the bottom two offset bits to match Riivolution. The Golden immediate at
`0x293366` therefore cannot be written as a standalone two-byte file patch: it
would overwrite the opcode at `0x293364`. The corrected exporter patches the
complete aligned word, preserving its `0x3880` instruction half. Tests now apply
the generated XML with Dolphin's offset rounding and check the resulting bytes.
The earlier byte/file-offset checks missed this loader behaviour. Stock-timer
success followed by a freeze with Golden changed is consistent with this defect;
the earlier emphasis on very short durations was not a confirmed diagnosis.

## Decision

**Yes: Custom Vehicle Garage can support substantial item gameplay editing.** The most practical first addition is item probabilities, followed by selected durations and speeds. Trailing/circling arrangements, physical properties and complete replacement behaviours are also possible, with progressively more testing and patch work.

There is no single universal item-properties file. Appearance files, inventory slots, physical objects, vehicle parameters and executable logic serve different purposes. A downloaded appearance pack does not carry a new gameplay implementation merely because its model resembles a different item.

This investigation changes no app features or installed game settings. Its accompanying script reads imported files and performs a sample edit entirely in memory. No modified game was launched. Findings labelled **observed** establish data layout or original values, not successful gameplay after modification.

## Evidence and coverage

The investigation combined repository review, Wiiki file-format documentation, public item patches and reverse-engineered source definitions. Public source is pinned where possible to Pulsar commit `820ad929c3c7141a0396692d8b0896d1546240fd`.

The local results are in [item-properties-inspection.json](item-properties-inspection.json). Reproduce the inspection from the project root with:

```powershell
python tools/investigate_item_data.py
```

The script uses the app's existing imported cache. It does not extract a disc, install a mod, contact a service or save game assets. Its JSON contains dimensions, hashes, original scalar observations and verification results. An optional `--data-root` selects another existing CVG data directory.

| Check | Result | What it establishes |
| --- | --- | --- |
| Parse the imported `ItemSlot.bin` | 1,811 bytes; 12 tables; 19 rows each | Exact stock layout for this import |
| Serialize without editing | Byte-identical | Lossless table handling is straightforward |
| Move one unit between two GP-human weights | Exactly two bytes change | A bounded probability edit is feasible |
| Replace that member inside the decompressed Common archive | Read-back succeeds; every other member unchanged | Compatibility with the existing archive writer |
| Read US behaviour-template object ID, count and use mode | All 19 match the documented templates | Usable starting points for guarded template patches |
| Inspect four collision tables | Each has 316 course-object entries | The relevant tables are already in the imported archive |
| Inspect selected US duration/speed constants | Values recorded below | Original values at the investigated file offsets |

Only US original game data was locally inspected. European, Japanese and Korean addresses exist in public references, but were **not** independently checked against imported binaries or tested in-game here. Kiosk/demo versions are outside the app's supported game IDs.

## What can be changed

| Property | Storage or mechanism | Evidence | Recommended treatment |
| --- | --- | --- | --- |
| Item weights by mode, position and human/CPU | `Race/Common.szs` → `ItemSlot.bin` | Format documentation plus local round trip | First release |
| Special-box item weights | Another table in the same file | Local dimensions and zero-column checks | Advanced section; preserve unused columns |
| Mushroom boost length | REL constant | Published regional patch; original US value observed | First batch of executable settings |
| Golden usable window | Immediate value in REL code | Published regional patch; original US value observed | Separate from boost length |
| Star and Mega duration | REL constants | Published regional patches; original US values observed | First batch of executable settings |
| Blooper ink on the character | REL constant | Published patch and original US value | Label precisely; screen ink is separate |
| Bullet Bill speed and landing speed | Two constants, plus optional cannon fix | Public patch and original US values | Model the two speeds and compatibility separately |
| Shell speed | Multiple constants and object update logic | Public definitions; distinct US constants observed | Trace phases before defining controls |
| Held item count, object type, trailing/circling | Behaviour templates; sometimes additional hooks | All original US templates checked; public configurable-item patch | Allow tested combinations only |
| Object scale, radii, fall/destruction flags and limits | Physical-object property templates/runtime structures | Reverse-engineered definitions | Experimental until each field is exercised |
| Items interacting with course objects | `GeoHitTableItem.bin` / `GeoHitTableItemObj.bin` | Documentation and imported files | Advanced interaction editor |
| Lightning recovery by race position | Signed frame table | Public four-region patch | Good later candidate |
| Bob-omb fuse timing | More than one code immediate | Public four-region patch | Determine each timer's role before offering one slider |
| POW targeting rules | Conditional code changes | Public patch | Named rule preset with tests |
| New mechanics such as Feather | Multiple hooks, graphics, item-use and event handling | Public engine implementation | Separate engine-backed feature |
| Additional independent inventory slots | Broad engine/UI/network changes | Not established by the inspected resources | Do not promise as an ordinary editor setting |

The physical fields are documented in Pulsar's [object-property definitions](https://github.com/MelgMKW/Pulsar/blob/820ad929c3c7141a0396692d8b0896d1546240fd/GameSource/MarioKartWii/Item/Obj/ObjProperties.hpp). Many adjacent fields remain unknown, so changing arbitrary words is not a reasonable product interface.

## Probability editing

The raw format is one table-count byte, then a column-count byte, row-count byte and row-major byte weights per table. The inspected layout is:

| Tables | Purpose | Columns × rows |
| --- | --- | --- |
| 0–1 | GP human / CPU | 12 × 19 each |
| 2–3 | VS human / CPU | 12 × 19 each |
| 4 | Online VS human | 12 × 19 |
| 5 | Special item boxes | 16 × 19 |
| 6–7 | Balloon Battle human / CPU | 3 × 19 each |
| 8–9 | Coin Runners human / CPU | 3 × 19 each |
| 10–11 | Online Balloon / Coin human | 3 × 19 each |

Race columns describe position, battle columns describe score/coin deficit, and special columns select box settings. The stored values are **weights**. With a column total of 200, one unit corresponds to 0.5%; for another total, display the normalized share rather than assume that conversion. This layout agrees with the [Wiiki format reference](https://mkwiiki.org/wiki/ItemSlot.bin).

Local observations refine the validation rules: normal race/battle columns total 200, while special-box columns 12–15, using zero-based indexing, are entirely zero. Preserve these unused columns. A blanket requirement that every column total 200 would alter valid original data. Prevent a user from accidentally clearing an active column; enabling previously unused special IDs needs separate testing.

An item receiving a positive weight is not a guarantee it will always be awarded. The game also performs eligibility, cooldown and capacity checks and processes VS tables for player count. These are separate from the raw file, as shown in the [item-selection definitions](https://github.com/MelgMKW/Pulsar/blob/820ad929c3c7141a0396692d8b0896d1546240fd/GameSource/MarioKartWii/Item/ItemSlot.hpp). One placeholder array type in that header does not describe the raw byte layout accurately; the actual imported file and the lossless round trip take precedence.

For a first UI, use item rows and position columns, distinct human/CPU and mode tabs, stock reset, copy between tables and a preview of normalized weights. Call these selection weights/chances before eligibility checks. Restrict battle combinations by tested support: the [object-item settings documentation](https://www.mkwiiki.org/wiki/Item_Settings_-_Objects) reports a Bullet Bill softlock on arenas without item routes. That report concerns spawned objects, but is sufficient reason to test any new battle-awarding path before enabling it.

## Durations, speeds and original defaults

These are **original US observations**, not suggested new values. Offsets below are offsets in the investigated `StaticR.rel` file, not RAM addresses or Gecko command words.

| Setting | File offset | Original value | Source of meaning |
| --- | --- | --- | --- |
| Mushroom boost timer | `0x3A5308` | 90 frames | [Mushroom Boost Modifier](https://mariokartwii.com/showthread.php?tid=1712) |
| Star timer | `0x3A5298` | 450 frames | [Star Timer Modifier](https://mariokartwii.com/showthread.php?tid=1704) |
| Mega timer | `0x3A51A4` | 450 frames | [Mega Timer Modifier](https://mariokartwii.com/showthread.php?tid=1705) |
| Blooper character-ink timer | `0x3A5394` | 450 frames | [Blooper Ink Timer Modifier](https://mariokartwii.com/showthread.php?tid=1701) |
| Golden usable-window immediate | `0x293366` | 450 frames | [Golden Length Modifier](https://mariokartwii.com/showthread.php?tid=1814) |
| Bullet normal speed | `0x3A51D8` | 145.0 | [Bullet Bill Speed Modifier](https://mariokartwii.com/showthread.php?tid=1688) |
| Bullet landing speed | `0x3A51D4` | 120.0 | Same patch reference |
| Green Shell deployment-speed constant | `0x395384` | 85.0 | [Deployment patch](https://mariokartwii.com/showthread.php?tid=243); phase requires gameplay confirmation |
| Second Green Shell speed constant | `0x395388` | 105.0 | [Named item constants](https://github.com/MelgMKW/Pulsar/blob/820ad929c3c7141a0396692d8b0896d1546240fd/GameSource/symbols.txt) |
| Fake Item Box hitbox constant | `0x394E04` | 58.0 | [Hitbox modifier](https://mariokartwii.com/showthread.php?tid=1568) |

The inspected REL is 4,902,804 bytes with SHA-256 `1168107f8fdef27a356df76036db55afe4fbf7752606dbac991726701133a617`. The script only reports this constant list for that recognized US revision.

There are several product implications:

- Golden's active window and each individual Mushroom boost need separate controls.
- The Blooper character-ink setting does not establish control over ink obscuring the screen.
- One published Bullet patch says its default normal speed is 144; this import contains 145. Read reset values from recognized original data rather than hard-code a forum example.
- The same Bullet patch's optional cannon instruction conflicts with a general speed modifier/LE-CODE. Treat it as a separate compatibility-dependent feature.
- Two nearby Green Shell constants have different values. A generic “shell speed” slider requires tracing which phase and direction each constant controls. Select a precise, verified control before combining public patches.
- A stored 16-bit quantity is not automatically safe over 0–65535. Runtime timers can be signed; use field-specific limits and conservative tested ranges. Keep frames as the exact stored unit, with seconds only as a display conversion after timing checks.

For completeness, [Lightning recovery](https://mariokartwii.com/showthread.php?tid=1938) has a position-dependent signed-frame table. [Bob-omb timing](https://mariokartwii.com/showthread.php?tid=762) changes two instruction values, rather than demonstrating one universal fuse field. A [POW targeting patch](https://mariokartwii.com/showthread.php?tid=1903) changes which positions are affected while retaining team/user exceptions. These are viable research targets, not locally validated options yet.

## Held items, circling and item identity

There are 19 inventory/roulette rows and 15 physical-object types. These identifiers also differ from the appearance-file categories. Use an explicit mapping; do not identify gameplay items by model filename or assume that inventory ID and object ID are interchangeable. The [identifier reference](https://mkwiiki.org/wiki/List_of_Identifiers) documents the distinction.

The documented behaviour record is 28 bytes and includes an object ID, count, use mode and use-function pointer. Modes cover use, fire, tail and circle. The game initializes runtime records from static templates, so an initialization-time template edit and an arbitrary write to the live table are not equivalent. See the [behaviour definitions](https://github.com/MelgMKW/Pulsar/blob/820ad929c3c7141a0396692d8b0896d1546240fd/GameSource/MarioKartWii/Item/ItemBehaviour.hpp) and [regional file-offset reference](https://mkwiiki.org/wiki/Filesystem/rel/StaticR.rel).

Local checks confirmed all 19 original template IDs/counts/modes, including trailing triple bananas and circling triple shells. This supports a promising small experiment: change triple bananas to circle, while preserving object type, count and unrelated fields. It still needs gameplay testing before becoming a supported preset.

Vega's [configurable-item patch](https://mariokartwii.com/showthread.php?pid=18641&tid=2569) demonstrates selectable object types, counts 1–3 and arrangements, including triple circling blue shells. Its discussion also reports crashes, items that retain their original use function, and Thunder Cloud autostart complications. Power-ups exposed as held/dropped objects do not necessarily activate as power-ups. Consequently, do not offer every slot/object/mode combination as supported or allow unlimited held counts.

Unknown record fields and function pointers must remain untouched unless a specific tested feature needs them. Prefer a small compatibility list over raw pointer editing.

## Physical behaviour and collisions

Physical-object definitions distinguish scale, multiple radii, draw distance, capacity, falling and destruction behaviour. These fields are promising but need per-item tests: a render scale is not proof that the collision volume or explosion radius scales with it. Raising object caps also affects allocations, memory and performance; it is not equivalent to increasing the held count.

For course-object interactions, the imported `GeoHitTableItem.bin` and `GeoHitTableItemObj.bin` each have 316 rows and 15 fields per object. The kart variants have 316 rows and four fields. The [file documentation](https://mkwiiki.org/wiki/Filesystem/Race/Common.szs/GeoHitTableItem.bin) and [interaction definitions](https://github.com/MelgMKW/Pulsar/blob/820ad929c3c7141a0396692d8b0896d1546240fd/GameSource/MarioKartWii/File/Tables/GeoHitTable.hpp) establish separate directions of interaction. These tables are not a universal item-to-kart damage editor.

Scope matters. A Common archive edit applies globally to the build. Per-track overrides depend on the receiving engine; [LE-CODE's supported override files](https://mkwiiki.org/wiki/LE-CODE/Distribution_FAQ) do not imply that stock Mario Kart Wii loads the same overrides.

Two related values already work through the vehicle editor: `mega_mushroom_scale` and `shock_scale`, shown as **Mega size** and **Shock size** in the advanced fields. The parser also recognizes rotating/trailing-item placement fields, although these are not currently listed as advanced controls. These are per-vehicle values. See `vehiclegarage/kartparam.py`, `vehiclegarage/stats.py` and the [vehicle-parameter reference](https://www.mkwiiki.org/wiki/Filesystem/Race/Common.szs/kartParam.bin).

## Coverage by inventory item

Every row below can have its roulette weight edited. Other entries describe candidates from the evidence above; they are not implemented settings.

| Item rows | Useful additional controls | Dependencies or limits |
| --- | --- | --- |
| Green Shell / Triple Green Shells | Speed phases, arrangement, count, physical size | Shared physical type; phases and collisions need tests |
| Red Shell / Triple Red Shells | Speed phases, arrangement, count | Homing/path logic is additional code |
| Banana / Triple Bananas | Arrangement, count, size | Circle preset is a focused first behaviour experiment |
| Fake Item Box | Collision radius, visual scale, placement | Hitbox and displayed size are separate |
| Mushroom / Triple Mushrooms | Boost duration, count | Uses vehicle boost logic |
| Golden Mushroom | Active window and boost duration | Two separate mechanisms |
| Bob-omb | Fuse phases, held arrangement, size | Explosion radius/damage need separate investigation |
| Blue Shell | Speed stages and held arrangements | Use functions, homing, dive and explosion are distinct |
| Lightning | Recovery time by position, award rules | Shared shock state can affect other shock sources |
| Star | Duration and movement constants | Verify interactions with other active effects |
| Mega Mushroom | Duration, per-vehicle Mega size | Shared Mega/Thunder Cloud movement constants |
| Blooper | Character-ink duration | Screen ink and targeting require different work |
| POW | Targeting rule, award rules | Position, team and user exceptions |
| Thunder Cloud | Autostart/pass/effect rules | Needs dedicated hooks and compatibility tests |
| Bullet Bill | Normal/landing speed | Routes, cannons, speed caps and ending rules |

The [kart movement definitions](https://github.com/MelgMKW/Pulsar/blob/820ad929c3c7141a0396692d8b0896d1546240fd/GameSource/MarioKartWii/Kart/KartMovement.hpp) show separate effect timers and shared movement constants. Avoid claiming that every effect can be tuned independently with one scalar.

## Completely new items

Changing a shell model into a boomerang does not implement returning flight or a new inventory slot. Pulsar's [Feather implementation](https://github.com/MelgMKW/Pulsar/blob/820ad929c3c7141a0396692d8b0896d1546240fd/PulsarEngine/Race/Feather.cpp) shows the larger integration: item activation, inventory handling, jump behaviour, graphics, collisions and event handling. It reuses an existing item path rather than simply extending `ItemSlot.bin` with an extra row.

A future CVG engine integration could provide named new-item modules. That should be a separate feature from scalar property editing. Pulsar has an [MIT licence](https://github.com/MelgMKW/Pulsar/blob/820ad929c3c7141a0396692d8b0896d1546240fd/LICENSE); any reused components still need their applicable notices and attribution checked. Public forum patch listings are useful references but were not established here as a reusable licensed code bundle.

## Integration design for this app

**Store gameplay rules per garage.** Appearance packs should remain selectable independently. One garage could have stock-looking shells with faster movement; another could use the same appearance pack with stock rules. Shared item types generally affect all players/CPUs using them. Per-player/per-vehicle item mechanics need explicit additional hooks.

Use a versioned `item-rules.json` sidecar keyed by garage ID, following the current item-selection sidecar pattern. Store stable logical setting IDs and sparse overrides; absence means stock. Include rules in garage duplication, export summaries and cache keys. Do not mutate the imported cache to save a preference.

The current build pipeline provides suitable seams:

- `items.py` / `item_browser.py`: appearance catalogue and pack selection. Add a separate rules section to the Items page, with human-readable values, stock reset and a build summary.
- `garages.py`: persist independent per-garage rules with the same expected-state/atomic-write approach used for selections.
- `export.py`: merge `ItemSlot.bin` and collision-table changes into the same staged Common archive as vehicle stats and appearance changes. There must be one combined output for a given archive.
- `lap_patch.py`: use its region verification and expected-byte checks as a design precedent. Generalize the patch assembly boundary so item and lap patches compose and overlapping writes fail clearly.
- `disc.py`: Common and StaticR are already imported. Some future code features may need additional original files; require those only when the selected feature needs them.

For executable changes, define a manifest per region and supported revision: setting ID, file/section offset, expected original bytes or fingerprint, value type, bounds, dependencies and write range. Region conversion is not one global offset: the [Pulsar version map](https://github.com/MelgMKW/Pulsar/blob/820ad929c3c7141a0396692d8b0896d1546240fd/GameSource/versions.txt) has many different ranges. RAM addresses and Gecko code types are not file offsets. Preserve relocations and original instructions outside the intended edit.

Continue using staged, atomic installation. Resetting an override should rebuild from original cache data; it should not attempt to undo a previous modified binary in place. Identical overlapping writes can only be merged under an explicit policy; conflicting writes must be rejected.

## Recommended delivery order and acceptance checks

1. **Probabilities:** strict lossless parser/writer, stock reset, race human/CPU tables, then tested battle and special-box support. Include every table in the data model even if some controls start as advanced/read-only. Verify intended byte differences, mode selection, fewer-player races and capacity/cooldown fallbacks.
2. **Selected timers and speeds:** Mushroom, Golden, Star and Mega timers first; accurately labelled Blooper character ink; Bullet normal/landing speed with compatibility handling. Read defaults from original data. Check original fingerprints, byte widths, signed limits, finite floats, and refuse unsupported revisions.
3. **Behaviour presets and physical properties:** start with circling triple bananas and a few tested count/arrangement presets. Add independent size/hitbox and collision options only after confirming their effects. Exercise use, drag, fire, dropping, respawn, item loss and simultaneous effects.
4. **Engine modules:** Feather-like mechanics, custom targeting and more complex replacement behaviours. Establish the runtime/loader boundary and packaging before exposing modules in the ordinary browser.

Before describing a feature as supported, test an actual built mod in Dolphin, then Wii hardware where relevant. Cover humans and CPUs, split-screen, original and custom tracks, missing-route arenas, cannons, active lap/stat/appearance edits, and repeat build/reset/install. Validate each region against original data before advertising it. Shared online sessions need matched gameplay rules and explicit compatibility testing; a successful cosmetic pack provides no evidence of gameplay synchronization.

The remaining work is implementation and gameplay validation, not a missing fundamental capability. **Start with per-garage probability editing and a small set of guarded timers.** Keep arbitrary behaviour combinations and new independent slots out of the first release.
