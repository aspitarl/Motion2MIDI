# Rig control

A program on the same PC (a rig's orchestrator) can turn Motion2MIDI's directions on and off and set its rate limit.
Code: `m2m/core/rig_control.py` (server, no Qt), `m2m/gui/rig_bridge.py` (runs each command on the window's tables).

## Why
A DAW can choke on many CC messages a second. So a direction should only send while something uses it, and the total
is capped. The orchestrator knows what is mapped; Motion2MIDI stays a plain MIDI controller that works without it.

## Commands
OSC over UDP to **127.0.0.1:7730** (only this PC can reach it; no password). Each message is `/m2m/COMMAND id args...`
with an int `id`; the answer goes back to the sender as `/reply id ok|error text`.

| Command | Arguments | Answer |
|---|---|---|
| `state` | | `rate=30`, then one line per direction: `cc=23 on Controller 1 y` (`(not connected)` at the end when it is) |
| `send` | CC, 1 or 0 | every direction with that CC: its Send box ticked or cleared, read back: `Controller 1 y: on` |
| `rate` | [N] | sets the limit when N is given (0 = no limit); `rate 30 messages a second` |

- `send` changes the table, exactly as clicking the Send box: the preset shows as changed, and a snapshot saved now keeps it.
  A soloed direction still wins over the others (the answer says so).
- Nothing is pushed: without commands Motion2MIDI sends what its tables say. If the orchestrator stops, nothing changes.
- The port is fixed (`M2M_RIG_PORT` overrides it, used by the tests). A second copy of the program cannot get the port;
  its Log says so and it runs without rig control.

## Rate limit
- At most N CC messages a second over all controllers and the distance output (`midi_out.RateLimiter`, burst of a tenth of a second).
- A value that has to wait is not queued: the newest value goes at the next tick with room, the CC sent longest ago first,
  so every direction gets its turn. The engine counts what waited (`Engine.held_back`).
- Default 30, a guess below what froze a DAW in one test (about 90 a second; about 20 a second was fine). Set it with `rate`;
  it is remembered across restarts (QSettings `rig_rate`).

## Tests
`tests/test_rig_control.py`: the codec and server over real UDP, parsing, the limit on a fake clock, and the window answering
over UDP while its event loop runs.
