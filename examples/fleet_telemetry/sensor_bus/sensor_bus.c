#include <stdlib.h>

#include "sensor_bus.h"

struct sensor_bus {
    int ticks;
};

sensor_bus_t *sensor_bus_open(void)
{
    sensor_bus_t *bus = calloc(1, sizeof(*bus));
    return bus;
}

sensor_sample_t sensor_bus_read(sensor_bus_t *bus)
{
    sensor_sample_t sample;
    bus->ticks++;
    sample.rpm = 900 + bus->ticks * 35;
    sample.temperature_c = 71.5 + bus->ticks * 0.4;
    return sample;
}

void sensor_bus_close(sensor_bus_t *bus)
{
    free(bus);
}
