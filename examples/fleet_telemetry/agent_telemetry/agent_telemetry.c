#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#include "sensor_bus.h"

int main(int argc, char *argv[])
{
    (void)argc;
    (void)argv;

    sensor_bus_t *bus = sensor_bus_open();
    if (bus == NULL) {
        fprintf(stderr, "agent_telemetry: sensor bus unavailable\n");
        return EXIT_FAILURE;
    }

    for (int tick = 0; tick < 5; tick++) {
        sensor_sample_t sample = sensor_bus_read(bus);
        printf("tick=%d rpm=%d temp_c=%.1f\n",
               tick, sample.rpm, sample.temperature_c);
    }

    sensor_bus_close(bus);
    return EXIT_SUCCESS;
}
