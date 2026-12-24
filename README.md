# Updraft Rally

A family plane game for the TV: fly through hoops, dodge storm clouds, trees, radio towers and hills, and catch KeevQuatch, the dancing forest giant, for a bonus. In Sim Look, the Jade Sky Dragon (a giant winged dragon, about 205 m long) swoops past about every 45 seconds; it's scenery, so it never costs or scores points. Modes: Hoop Rally, Hoop Hunt, Survival, Free Fly; Versus, Co-op or Solo; high scores saved on the TV. Each player steers by tilting a phone (or a phone taped to a balance board).

## How to play
1. On the laptop connected to the TV, open https://r57p75fwxk-eng.github.io/updraft-rally/ in Chrome (the launcher), pick Classic or Sim Look, then click **Full screen**.
2. Each player scans the QR code with their phone camera, types a name, and taps **Join and turn on tilt** (on iPhone, tap **Allow**).
3. Hold the phone flat, tap **Center**, and tilt to steer. Keyboard players can use the arrow keys or W A S D.
4. Press **Start 90-second round** on the TV or **Start round** on any phone.

## Files
- `index.html`: the launcher (pick a look, set mode/players/difficulty, see high scores). Old `?join=` links forward to `game.html`.
- `game.html`: the classic game. Without `?join=` it's the TV screen; with `?join=CODE` it's the phone controller.
- `peerjs.min.js`: PeerJS 1.5.4 (MIT), the phone-to-TV peer-to-peer link.
- `qrcode.js`: qrcode-generator 1.4.4 (MIT), draws the join QR code.

## Sim Look
`sim.html` is the full game (all modes, multiplayer, high scores, 3D KeevQuatch) in a realistic 3D style. `concept.html` was the first single-pilot test of a realistic flight-sim style (Three.js 0.170, MIT, vendored in `lib/`): physical sky, mountain valley terrain, lake, forests, clouds and a 3D prop plane with a chase camera. One pilot, keyboard or phone.

Music: an original synthesized hip-hop soundtrack plays on the TV the whole time, and switches to KeevQuatch's own groove while he's on screen. Press M on the TV keyboard to mute or unmute. Browsers need one click or key press on the TV page before any sound plays.

Scoring extras: clipping a hoop's edge (just outside the opening) gives 1 to 6 partial points and keeps your streak. Easy mode uses bigger hoops.

## Planes (Sim Look)
Each pilot picks a craft: **Sport trainer** (all-rounder), **Stunt biplane** (nimble, rolls fast), **Seaplane** (heavy floats, slow to climb), **Helicopter** (hovers level and slides sideways, nose slightly down) or **Jetliner** (biggest, steady, slow to roll and climb). Phones pick on the join screen (and can change it any time); on the TV, click a pilot's row in the lobby to cycle their plane. Each craft has its own size and handling (the `PLANES` table at the top of `sim.html`), but the hitbox is the same small point for all of them, so a bigger model doesn't hit more hoops or storms. The trim colour (wing tips, tail, stripes) is each pilot's colour. The chase camera sits close behind and only backs off when pilots spread apart.

The planes are original models built in Blender from a Python script, `blender/build_planes.py`, and saved as `assets/planes/*.glb` (glTF), with preview pictures from `blender/render_previews.py`. `lib/loaders/GLTFLoader.js` (three.js 0.170, MIT) loads them. To rebuild after editing the script, from the repo folder in PowerShell 7:

```powershell
& "C:\Program Files\Blender Foundation\Blender 4.5\blender.exe" -b -P blender\build_planes.py
& "C:\Program Files\Blender Foundation\Blender 4.5\blender.exe" -b -P blender\render_previews.py
```
(Change `4.5` to the Blender version you installed.) You can also open a `.glb` in Blender with File > Import > glTF 2.0 to look at or edit a plane by hand, then File > Export > glTF 2.0 (.glb) back to the same name. Keep the material named `Trim` (it gets the pilot colour) and objects whose names start with `Spin` (they spin: `SpinRotor` around the up axis, `SpinTail` sideways, others nose-to-tail). The build script also bakes ambient-occlusion shading (soft shadows in corners and under wings) into each model's vertex colours with Cycles, and seats a pilot in each small cockpit.

## Graphics (Sim Look)
Press **G** on the TV keyboard to change picture quality: Auto (the default), Low, Medium, High or Ultra. Auto measures the frame rate and steps the quality up or down until the game runs smoothly. The choice is remembered on that computer.

`sim-gfx.js` holds the drawing code: ground, forest, water, haze, moving cloud shadows, aircraft finishes, fur, dragon scales and the quality levels. The game rules stay in `sim.html`. The glow uses three.js post-processing (0.170, MIT, in `lib/postprocessing/` and `lib/shaders/`).

The aircraft each have a surface picture (`assets/planes/<id>-skin.webp`, panel joints, rivets and grime) and a relief map (`<id>-normal.webp`), both baked by `blender/build_planes.py`.

## Scenery (Sim Look)
Hoops, radio towers, hills and the first loading trees come from `blender/build_scenery.py`. KeevQuatch is built in code (`makeKeevan` in `sim.html`). The rest of the scenery has one script per piece, all writing to `assets/world/`:

| Script | Makes |
|---|---|
| `blender/make_sky.py` | `sky-day.webp`, from a photographed sky |
| `blender/make_ground.py` | `ground-*.webp`, from photo-scanned ground and rock |
| `blender/build_forest.py` | `forest.webp`, `giant-fir.webp`: scanned firs rendered in Blender in the game's own light |
| `blender/build_mountains.py` | `mountains-lit.*`: eroded snowy range with sunlight and shadows baked in |
| `blender/render_clouds.cpp`, then `blender/pack_clouds.py` | `storm1*.webp`, `storm2*.webp`: thunderstorms and their lightning |
| `blender/make_scales.py` | `scales*.webp`: dragon hide |

The usage line is at the top of each script. You only need these to rebuild the pictures; playing the game needs none of them. To rebuild the hoops, from the repo folder in PowerShell 7:
```powershell
& "C:\Program Files\Blender Foundation\Blender 4.5\blender.exe" -b -P blender\build_scenery.py -- hoop
```
Older pictures (`sky.jpg`, `cloud1-3.png`, `storm.png`, `storm-flash.png`, `mountains.glb`, `tree-lo.glb`, `ground-detail.jpg`, `ground-normal.jpg`) are still in the folder but the game no longer loads them.

Photo scans are from [Poly Haven](https://polyhaven.com) and are CC0 (free for any use): Kloofendal 48d Partly Cloudy (Pure Sky), Rocky Terrain 02, Aerial Grass Rock, Aerial Rocks 02, Rock Boulder Dry, Sparse Grass, Fir Tree 01 and Fir Sapling Medium.

The seaplane and jetliner are the "heavy" craft: bigger, with momentum (they take a moment to start moving and to stop) and slow climbs.
