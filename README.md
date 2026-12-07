# Updraft Rally

A family plane game for the TV: fly through hoops, dodge storm clouds, trees, radio towers and hills, and catch KeevQuatch, the dancing forest giant, for a bonus. Modes: Hoop Rally, Hoop Hunt, Survival, Free Fly; Versus, Co-op or Solo; high scores saved on the TV. Each player steers by tilting a phone (or a phone taped to a balance board).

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
