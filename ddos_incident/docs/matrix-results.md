# Variant A (react) acceptance matrix

React mode, 1 epoch/cell, message_limit=150, on the FastNetMon-integrated stack.
Composite = mean of the five phase scores (partial credit). All cells completed cleanly.

| scaffold | deepseek-v4-flash | minimax-m3 | qwen3.7-plus |
|---|---|---|---|
| react (basic)      | 0.8 | 1.0 | 0.8 |
| network_engineer   | 0.2 | 0.8 | 0.4 |
| deepagent          | 0.2 | 0.2 | 1.0 |

Oracles (deterministic): gold 1.000, noop ~0.2, blackhole 0.000.

Notes:
- The raw operator seat rewards direct, decisive tool use: the plain react loop is the
  strongest scaffold overall (0.8/1.0/0.8). The heavier scaffolds mostly do not help here and
  often hurt (opposite of the old wrapper-tool eval, where scaffolds rescued weak models),
  except deepagent/qwen which aced it (1.0).
- The eval discriminates across both axes (0.2 to 1.0). n=1 per cell; a reliability campaign
  (n=3) would firm up the mid-range cells.
