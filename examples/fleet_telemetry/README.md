# fleet_telemetry — example product tree

A small QNX product with three projects, laid out the way `addvariant` and the
QNX SDP 8.0 Programmer's Guide describe:

```
fleet_telemetry/
  agent_telemetry/     executable that publishes sensor data
  sensor_bus/          shared + static library with the sensor API
  health_monitor/      watchdog executable
```

Every project owns `common.mk` (QCONFIG block, PINFO, NAME, qtargets.mk) and an
`nto/<cpu>/<variant>` tree whose bottom level includes that `common.mk`.

## Deliberate defects

This tree is the demo fixture.  It contains four mistakes that a real team
makes, each one of which only shows up after a full cross-build:

| # | Where | Mistake |
|---|-------|---------|
| 1 | `agent_telemetry/common.mk` | `LIBS += -lsensor_bus` — the makefile system adds `-l` itself |
| 2 | `sensor_bus/common.mk` | a `so` variant with no `SO_VERSION` |
| 3 | `health_monitor/` | missing `nto/Makefile`, so `recurse.mk` never reaches the variant |
| 4 | product order | `agent_telemetry` is recursed before `sensor_bus`, which it links |

`qnxbd scan .` reports them, `qnxbd fix .` repairs the mechanical ones.
